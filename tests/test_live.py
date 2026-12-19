import asyncio
from contextlib import asynccontextmanager, nullcontext
from io import BytesIO
from types import SimpleNamespace

from google.genai import types
from PIL import Image

import live
import vision


def voz(dados):
    parte = types.Part.from_bytes(data=dados, mime_type="audio/pcm;rate=24000")
    return types.LiveServerContent(model_turn=types.Content(parts=[parte]))


def tocar(sessao, tamanho):
    saida = bytearray(tamanho)
    sessao._tocar(saida, tamanho // 2, None, None)
    return bytes(saida)


def test_sinal_quase_nulo_se_recupera_com_audio_e_reinicia_apos_pausa(monkeypatch):
    sessao = live.SessaoAoVivo(None, 1, lambda *_: None)
    tempos = iter((1, 2, 3, 4, 4.02, 4.04, 8))
    monkeypatch.setattr(live, "monotonic", lambda: next(tempos))
    fraco = b"\x02\x00" * 320
    for _ in range(4):
        sessao._capturar_audio(fraco, 320, None, None)
    assert sessao.sinal[0] - sessao.inicio_sinal_fraco == 3
    sessao._capturar_audio(b"\x00\x10" * 320, 320, None, None)
    assert sessao.inicio_sinal_fraco is None
    sessao._capturar_audio(fraco, 320, None, None)
    sessao._capturar_audio(fraco, 320, None, None)
    assert sessao.inicio_sinal_fraco == 8
    assert sessao._microfone[-1] == fraco


def test_tela_e_microfone_durante_reproducao(monkeypatch):
    async def verificar():
        quadros = []
        microfone_recebido = asyncio.Event()
        voz_recebida = asyncio.Event()
        segundo_envio = asyncio.Event()
        liberar_envio = asyncio.Event()
        eventos = []
        sessao = live.SessaoAoVivo(None, 2, lambda *evento: eventos.append(evento))

        async def receber():
            yield types.LiveServerMessage(server_content=voz(b"1234"))
            voz_recebida.set()
            await asyncio.Future()

        async def enviar(video=None, audio=None):
            if audio:
                assert audio.data == b"\x10\x00\xf0\xff"
                microfone_recebido.set()
            else:
                quadros.append(video.data)
                if len(quadros) == 2:
                    segundo_envio.set()
                    await liberar_envio.wait()

        @asynccontextmanager
        async def conectar(model, config):
            assert config.realtime_input_config.turn_coverage == "TURN_INCLUDES_AUDIO_ACTIVITY_AND_ALL_VIDEO"
            yield SimpleNamespace(receive=receber, send_realtime_input=enviar)

        imagens = iter((b"janela A", b"janela B"))

        def capturar(monitor):
            assert monitor == 2
            return next(imagens)

        monkeypatch.setattr(live, "capturar_tela", capturar)
        cliente = SimpleNamespace(live=SimpleNamespace(connect=conectar))
        tarefa = asyncio.create_task(live.ate_primeira_concluir(
            sessao._conectar(cliente), sessao._esperar_parada()
        ))
        try:
            await voz_recebida.wait()
            assert tocar(sessao, 2) == b"12"
            sessao._capturar_audio(b"\x10\x00\xf0\xff", 2, None, None)
            assert sessao.sinal[1] == 16
            await segundo_envio.wait()
            await microfone_recebido.wait()
            assert sessao.ultimo_quadro[1] == b"janela A"
            assert tocar(sessao, 2) == b"34"
            liberar_envio.set()
            await asyncio.sleep(0)
            assert sessao.ultimo_quadro[1] == b"janela B"
            assert quadros == [b"janela A", b"janela B"]
        finally:
            sessao.parar.set()
            await asyncio.wait_for(tarefa, 0.5)

    asyncio.run(asyncio.wait_for(verificar(), 5))


def test_interromper_audio_preserva_proximo_turno():
    sessao = live.SessaoAoVivo(None, 1, lambda *_: None)
    sessao._processar_conteudo(voz(b"ab"))
    sessao.interromper_fala()
    sessao._processar_conteudo(voz(b"cd"))
    assert tocar(sessao, 4) == bytes(4)
    sessao._processar_conteudo(types.LiveServerContent(turn_complete=True))
    longo = b"xy" * (24_000 * 21)
    sessao._processar_conteudo(voz(longo))
    assert tocar(sessao, len(longo)) == longo
    sessao._processar_conteudo(types.LiveServerContent(turn_complete=True))
    sessao.interromper_fala()
    sessao._processar_conteudo(voz(b"ef"))
    assert tocar(sessao, 2) == b"ef"


def test_captura_converte_pixels_do_monitor_em_jpeg(monkeypatch):
    quadro = SimpleNamespace(size=(1920, 1080), bgra=b"\x00\x00\xff\x00" * (1920 * 1080))
    captura = SimpleNamespace(monitors=["todos", "principal"], grab=lambda _: quadro)
    monkeypatch.setattr(vision.mss, "mss", lambda: nullcontext(captura))
    with Image.open(BytesIO(vision.capturar_tela())) as imagem:
        assert imagem.size == (1600, 900)
        assert imagem.format == "JPEG"
        assert imagem.getpixel((0, 0))[0] > 250


def test_encerrar_cancela_envio_travado(monkeypatch):
    async def verificar():
        iniciou = asyncio.Event()
        cancelado = asyncio.Event()
        sessao = live.SessaoAoVivo(None, 1, lambda *_: None)
        monkeypatch.setattr(live, "capturar_tela", lambda _: b"imagem")

        async def enviar(video):
            iniciou.set()
            try:
                await asyncio.Future()
            finally:
                cancelado.set()

        tarefa = asyncio.create_task(live.ate_primeira_concluir(
            sessao._enviar_tela(SimpleNamespace(send_realtime_input=enviar)),
            sessao._esperar_parada(),
        ))
        await iniciou.wait()
        sessao.parar.set()
        await tarefa
        assert cancelado.is_set()
        assert sessao.ultimo_quadro is None

    asyncio.run(asyncio.wait_for(verificar(), 2))


def test_falha_de_audio_preserva_perguntas_sobre_a_tela(monkeypatch):
    async def verificar():
        eventos, perguntas = [], []
        sessao = live.SessaoAoVivo(None, 1, lambda *evento: eventos.append(evento))
        sessao.perguntas.append("Onde está o erro?")
        def dispositivo(*args):
            raise RuntimeError("Dispositivo indisponível")
        @asynccontextmanager
        async def cliente():
            yield None
        async def enviar(video=None, text=None):
            if text:
                assert sessao.ultimo_quadro[1] == b"codigo"
                perguntas.append(text)
                sessao.parar.set()
        async def conversar(_cliente):
            canal = SimpleNamespace(send_realtime_input=enviar)
            await live.ate_primeira_concluir(sessao._enviar_microfone(canal), sessao._enviar_tela(canal))
        monkeypatch.setattr(live, "get_api_key", lambda: "teste")
        monkeypatch.setattr(live.genai, "Client", lambda **_: SimpleNamespace(aio=cliente()))
        monkeypatch.setattr(live, "fluxo_audio", dispositivo)
        monkeypatch.setattr(live, "capturar_tela", lambda _: b"codigo")
        monkeypatch.setattr(sessao, "_manter_conexao", conversar)
        await sessao.executar()
        assert sessao.microfone_indisponivel and sessao.saida_indisponivel
        assert perguntas == ["Onde está o erro?"]
        assert [tipo for tipo, _ in eventos] == ["aviso", "aviso"]

    asyncio.run(asyncio.wait_for(verificar(), 2))
