from __future__ import annotations

import asyncio
import threading
from collections import deque
from contextlib import ExitStack
from time import monotonic

from google import genai
from google.genai import errors, types
from websockets.exceptions import ConnectionClosed

from config import GEMINI_LIVE_MODEL, get_api_key
from audio_windows import fluxo_audio, pico_pcm
from prompts import MENTOR_PROMPT
from vision import capturar_tela


async def ate_primeira_concluir(*corrotinas):
    tarefas = [asyncio.create_task(corrotina) for corrotina in corrotinas]
    try:
        concluidas, _ = await asyncio.wait(tarefas, return_when=asyncio.FIRST_COMPLETED)
        for tarefa in concluidas:
            tarefa.result()
    finally:
        for tarefa in tarefas:
            tarefa.cancel()
        await asyncio.gather(*tarefas, return_exceptions=True)


class SessaoAoVivo:
    def __init__(self, dispositivo, monitor, emitir, saida=None):
        self.dispositivo = dispositivo
        self.monitor = monitor
        self.emitir = emitir
        self.dispositivo_saida = saida
        self.sinal = None
        self.inicio_sinal_fraco: float | None = None
        self.microfone_indisponivel = False
        self.saida_indisponivel = False
        self.perguntas = deque()
        self.parar = threading.Event()
        self.mudo = threading.Event()
        self.ultimo_quadro: tuple[float, bytes] | None = None
        self._microfone = deque(maxlen=20)  # Até 400 ms, priorizando áudio recente.
        self._saida = bytearray()
        self._trava = threading.Lock()
        self._gerando_voz = False
        self._ignorar_turno = False
        self._handle = None

    def interromper_fala(self):
        with self._trava:
            self._saida.clear()
            self._ignorar_turno = self._gerando_voz

    def _capturar_audio(self, dados, frames, tempo, status):
        agora = monotonic()
        pico = pico_pcm(dados)
        if pico > 8:  # Aproximadamente -72 dBFS em PCM de 16 bits.
            self.inicio_sinal_fraco = None
        elif self.inicio_sinal_fraco is None or self.sinal is None or agora - self.sinal[0] > 1:
            self.inicio_sinal_fraco = agora
        self.sinal = agora, pico
        self._microfone.append(bytes(dados))

    def _tocar(self, destino, frames, tempo, status):
        with self._trava:
            if self.parar.is_set() or self.mudo.is_set():
                self._saida.clear()
            tamanho = len(destino)
            destino[:] = bytes(self._saida[:tamanho]).ljust(tamanho, b"\0")
            del self._saida[:tamanho]

    async def _enviar_microfone(self, sessao):
        while not self.parar.is_set():
            if self.perguntas and self.ultimo_quadro:
                await sessao.send_realtime_input(text=self.perguntas.popleft())
            if self._microfone:
                audio = types.Blob(data=self._microfone.popleft(), mime_type="audio/pcm;rate=16000")
                await sessao.send_realtime_input(audio=audio)
            else:
                await asyncio.sleep(0.01)

    async def _enviar_tela(self, sessao):
        while not self.parar.is_set():
            inicio = monotonic()
            imagem = await asyncio.to_thread(capturar_tela, self.monitor)
            if self.parar.is_set():
                return
            async with asyncio.timeout(10):
                await sessao.send_realtime_input(video=types.Blob(data=imagem, mime_type="image/jpeg"))
            self.ultimo_quadro = monotonic(), imagem
            await asyncio.sleep(max(0, inicio + 1 - monotonic()))

    def _processar_conteudo(self, conteudo):
        with self._trava:
            if conteudo.interrupted:
                self._saida.clear()
                self._gerando_voz = self._ignorar_turno = False
            if conteudo.model_turn:
                for parte in conteudo.model_turn.parts or ():
                    audio = parte.inline_data
                    if audio and audio.data and (audio.mime_type or "").startswith("audio/pcm"):
                        self._gerando_voz = True
                        if not self.saida_indisponivel and not self.mudo.is_set() and not self._ignorar_turno:
                            self._saida.extend(audio.data)
            if conteudo.turn_complete:
                self._gerando_voz = self._ignorar_turno = False

        for autor, transcricao in (("Você", conteudo.input_transcription),
                                   ("Jarvis", conteudo.output_transcription)):
            if transcricao and transcricao.text:
                self.emitir("texto", (autor, transcricao.text))
        if conteudo.turn_complete:
            self.emitir("fim_turno", None)

    async def _receber(self, sessao):
        while not self.parar.is_set():
            async for mensagem in sessao.receive():
                atualizacao = mensagem.session_resumption_update
                if atualizacao and atualizacao.resumable and atualizacao.new_handle:
                    self._handle = atualizacao.new_handle
                if mensagem.server_content:
                    self._processar_conteudo(mensagem.server_content)
                if mensagem.go_away:
                    return

    async def _conectar(self, cliente):
        config = types.LiveConnectConfig(
            response_modalities=["AUDIO"],
            system_instruction=MENTOR_PROMPT + "\nResponda em português à fala dirigida a você, "
            "inclusive cumprimentos e perguntas sem relação com a tela. "
            "Use o quadro mais recente quando ele ajudar a responder. "
            "Ao depurar, cite o erro ou trecho legível, sugira uma correção e como verificá-la. "
            "Quando o trecho estiver ilegível, peça para ampliar o editor.",
            realtime_input_config=types.RealtimeInputConfig(
                turn_coverage=types.TurnCoverage.TURN_INCLUDES_AUDIO_ACTIVITY_AND_ALL_VIDEO,
            ),
            input_audio_transcription=types.AudioTranscriptionConfig(),
            output_audio_transcription=types.AudioTranscriptionConfig(),
            context_window_compression=types.ContextWindowCompressionConfig(
                sliding_window=types.SlidingWindow(),
            ),
            session_resumption=types.SessionResumptionConfig(handle=self._handle),
        )
        async with cliente.live.connect(model=GEMINI_LIVE_MODEL, config=config) as sessao:
            self._microfone.clear()
            self.emitir("estado", "Aguardando primeira imagem")
            await ate_primeira_concluir(
                self._enviar_microfone(sessao), self._enviar_tela(sessao), self._receber(sessao)
            )

    async def _manter_conexao(self, cliente):
        falhas = 0
        while not self.parar.is_set():
            inicio = monotonic()
            try:
                await self._conectar(cliente)
                falhas = 0
            except (errors.APIError, ConnectionClosed, OSError) as erro:
                if monotonic() - inicio > 30:
                    falhas = 0
                falhas += 1
                codigo = getattr(erro, "code", None)
                if falhas >= 3 or (codigo and codigo not in {500, 502, 503, 504, 1001, 1006, 1011, 1012, 1013}):
                    raise
            if not self.parar.is_set():
                with self._trava:
                    self._saida.clear()
                    self._gerando_voz = self._ignorar_turno = False
                self.ultimo_quadro = None
                self.emitir("fim_turno", None)
                self.emitir("estado", "Reconectando ao Gemini Live")
                await asyncio.sleep(2)

    async def _esperar_parada(self):
        while not self.parar.is_set():
            await asyncio.sleep(0.05)

    async def executar(self):
        async with genai.Client(api_key=get_api_key(), http_options={"api_version": "v1beta"}).aio as cliente:
            with ExitStack() as dispositivos:
                try:
                    dispositivos.enter_context(fluxo_audio(self.dispositivo, True, self._capturar_audio))
                except RuntimeError as erro:
                    self.microfone_indisponivel = True
                    self.emitir("aviso", f"{erro}\nVocê pode digitar perguntas sobre a tela.")
                try:
                    dispositivos.enter_context(fluxo_audio(self.dispositivo_saida, False, self._tocar))
                except RuntimeError as erro:
                    self.saida_indisponivel = True
                    self.emitir("aviso", f"{erro}\nAcompanhe as respostas pela transcrição.")
                await ate_primeira_concluir(self._manter_conexao(cliente), self._esperar_parada())
