from __future__ import annotations

import asyncio
import ctypes
import queue
import threading
from io import BytesIO
from math import log10
from time import monotonic

import customtkinter as ctk
from tkinter import messagebox
from PIL import Image

from brain import pensar
from audio_windows import dispositivos_audio, pico_pcm
from config import MICROFONE_PREFERIDO
from initiative import Iniciativa
from listener import ouvir
from live import SessaoAoVivo
from memory import salvar_memoria
from speaker import falar, interromper_fala
from tray import iniciar_bandeja
from vision import capturar_tela, listar_monitores


ESTADOS = {
    "Disponível": "#FFC085",
    "Ouvindo": "#FF9F54",
    "Pensando": "#FFD083",
    "Falando": "#FFC085",
    "Acompanhando estudos": "#FF9F54",
    "Pausado": "#A3A3A3",
    "Desconectado": "#F87171",
}
FUNDO = "#171310"
PAINEL = "#241B16"
BORDA = "#503323"
LARANJA = "#F8883D"
CLARO = "#FFF1E5"
SECUNDARIO = "#BFA99A"


def garantir_instancia_unica() -> int | None:
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p)
    kernel.CreateMutexW.restype = ctypes.c_void_p
    kernel.CloseHandle.argtypes = (ctypes.c_void_p,)
    mutex = kernel.CreateMutexW(
        None,
        True,
        "MentorAI-SingleInstance",
    )
    if not mutex:
        raise RuntimeError("Não foi possível criar o bloqueio da instância.")
    if ctypes.get_last_error() == 183:
        kernel.CloseHandle(mutex)
        return None
    return mutex


class MentorInterface:
    def __init__(self) -> None:
        ctk.set_appearance_mode("dark")
        self.app = ctk.CTk(fg_color=FUNDO)
        self.app.title("Jarvis")
        self.app.geometry("490x700")
        self.app.minsize(430, 550)

        self.eventos: queue.Queue = queue.Queue()
        self.ocupado = False
        self.cancelamento = threading.Event()
        self.cancelamento_fala = threading.Event()
        self.falando = False
        self.cancelamento_mic = None
        self.indice_microfone = None
        self.sinal_ditado = None
        self.dica_pendente = False
        self.geracao_acompanhamento = 0
        self.iniciativa = Iniciativa()
        self.live: SessaoAoVivo | None = None
        self.ultimo_envio = None
        self.live_textos: dict[str, str] = {}

        self.voz_ativa = ctk.BooleanVar(value=True)
        self.acompanhamento = ctk.BooleanVar(value=False)
        self.microfone_ativo = ctk.BooleanVar(value=False)
        self.sobreposta = ctk.BooleanVar(value=False)

        self._criar_interface()
        self._configurar_tray()
        self._configurar_atalho_global()
        self.app.protocol("WM_DELETE_WINDOW", self.app.iconify)
        self.app.after(100, self._atualizar_interface)
        self.app.after(60000, self._ciclo_acompanhamento)

    def _criar_interface(self) -> None:
        cabecalho = ctk.CTkFrame(self.app, fg_color=PAINEL, corner_radius=16)
        cabecalho.pack(padx=16, pady=(16, 8), fill="x")
        titulo = ctk.CTkLabel(
            cabecalho, text="Jarvis", text_color=CLARO,
            font=("Segoe UI", 34, "bold"),
        )
        titulo.grid(row=0, column=0, padx=16, pady=(10, 0), sticky="w")

        self.status = ctk.CTkLabel(
            cabecalho,
            text="Disponível",
            text_color=ESTADOS["Disponível"],
            font=("Segoe UI", 13),
        )
        self.status.grid(row=0, column=1, padx=16, pady=(10, 0), sticky="e")
        cabecalho.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            cabecalho, text="Assembly  /  C  /  Python",
            text_color=SECUNDARIO, font=("Segoe UI", 13),
        ).grid(row=1, column=0, padx=16, pady=(0, 10), sticky="w")
        self.parcial = ctk.CTkLabel(cabecalho, text="", wraplength=390, anchor="w")
        self.botao_live = ctk.CTkButton(
            self.app, text="Iniciar Ao vivo · voz, tela e dicas",
            command=self.alternar_live, height=38,
            fg_color=LARANJA, hover_color="#FFAA71", text_color=FUNDO,
        )
        self.botao_live.pack(padx=15, pady=4, fill="x")

        self.conversa = ctk.CTkTextbox(
            self.app,
            font=("Segoe UI", 14),
            wrap="word",
            fg_color=PAINEL,
            text_color=CLARO,
            border_width=1,
            border_color=BORDA,
            corner_radius=12,
        )
        self.conversa.pack(
            padx=15,
            pady=(4, 10),
            fill="both",
            expand=True,
        )
        self.conversa.insert(
            "end",
            "Jarvis: Para conversar enquanto compartilha a tela, escolha o monitor "
            "e clique em Iniciar Ao vivo.\n\n",
        )

        self.entrada = ctk.CTkEntry(
            self.app,
            placeholder_text="Qual exercício ou conceito vamos estudar?",
            height=42,
            fg_color=PAINEL,
            border_color=BORDA,
            text_color=CLARO,
        )
        self.entrada.pack(padx=15, fill="x")
        self.entrada.bind("<Return>", lambda evento: self.enviar())

        botoes = ctk.CTkFrame(self.app, fg_color="transparent")
        botoes.pack(padx=15, pady=8, fill="x")

        ctk.CTkButton(
            botoes,
            text="Conversar",
            command=self.enviar,
            height=38,
            fg_color=LARANJA, hover_color="#FFAA71", text_color=FUNDO,
        ).grid(row=0, column=0, padx=(0, 5), pady=4, sticky="ew")

        ctk.CTkButton(
            botoes,
            text="Analisar tela",
            command=self.analisar_tela,
            height=38,
            fg_color=BORDA, hover_color="#694329", text_color=CLARO,
        ).grid(row=0, column=1, padx=(5, 0), pady=4, sticky="ew")

        ctk.CTkButton(
            botoes,
            text="Guardar memória",
            command=self.guardar_memoria,
            height=38,
            fg_color=PAINEL, hover_color=BORDA, text_color=CLARO,
        ).grid(row=1, column=0, padx=(0, 5), pady=4, sticky="ew")

        ctk.CTkButton(
            botoes,
            text="Interromper fala",
            command=self.interromper_fala,
            height=38,
            fg_color=PAINEL, hover_color=BORDA, text_color=CLARO,
        ).grid(row=1, column=1, padx=(5, 0), pady=4, sticky="ew")

        botoes.grid_columnconfigure((0, 1), weight=1)

        opcoes = ctk.CTkFrame(self.app, fg_color=PAINEL, corner_radius=12)
        opcoes.pack(padx=15, pady=(0, 10), fill="x")

        ctk.CTkSwitch(
            opcoes,
            text="Resposta por voz",
            variable=self.voz_ativa,
            command=self._alternar_voz,
            progress_color=LARANJA,
        ).grid(row=0, column=0, padx=8, pady=6, sticky="w")

        self.ditado = ctk.CTkSwitch(
            opcoes,
            text="Conversa por voz",
            variable=self.microfone_ativo,
            command=self.alternar_microfone,
            progress_color=LARANJA,
        )
        self.ditado.grid(row=0, column=1, padx=8, pady=6, sticky="w")

        ctk.CTkSwitch(
            opcoes,
            text="Dicas de código",
            variable=self.acompanhamento,
            command=self.alternar_acompanhamento,
            progress_color=LARANJA,
        ).grid(row=1, column=0, padx=8, pady=6, sticky="w")

        ctk.CTkSwitch(
            opcoes,
            text="Sobrepor janela",
            variable=self.sobreposta,
            progress_color=LARANJA,
            command=lambda: self.app.attributes(
                "-topmost",
                self.sobreposta.get(),
            ),
        ).grid(row=1, column=1, padx=8, pady=6, sticky="w")

        opcoes.grid_columnconfigure((0, 1), weight=1)

        self.entradas = dispositivos_audio()
        nomes = list(self.entradas)
        self.microfone_nome = ctk.CTkComboBox(
            opcoes,
            values=nomes or ["Nenhum microfone encontrado"],
            state="readonly",
            command=self._trocar_microfone,
            border_color=BORDA, button_color=BORDA, button_hover_color="#694329",
        )
        self.microfone_nome.grid(
            row=2,
            column=0,
            padx=8,
            pady=6,
            sticky="ew",
        )

        monitores = listar_monitores()
        nomes_monitores = [
            f"Monitor {item['indice']}"
            for item in monitores
        ]
        self.monitor_nome = ctk.CTkComboBox(
            opcoes,
            values=nomes_monitores or ["Nenhum monitor"],
            state="readonly",
            border_color=BORDA, button_color=BORDA, button_hover_color="#694329",
        )
        self.monitor_nome.grid(
            row=2,
            column=1,
            padx=8,
            pady=6,
            sticky="ew",
        )

        if nomes:
            self.microfone_nome.set(MICROFONE_PREFERIDO if MICROFONE_PREFERIDO in self.entradas else nomes[0])
        if nomes_monitores:
            self.monitor_nome.set(nomes_monitores[0])
        self.saidas = {f"Saída · {nome}": i for nome, i in dispositivos_audio(entrada=False).items()}
        self.saida_nome = ctk.CTkComboBox(opcoes, values=list(self.saidas) or ["Sem saída de áudio"],
                                          state="readonly")
        self.saida_nome.grid(row=3, column=1, padx=8, pady=6, sticky="ew")
        self.saida_nome.set(next(iter(self.saidas), "Sem saída de áudio"))
        self.nivel_mic = ctk.CTkLabel(opcoes, text="Microfone desligado", text_color=SECUNDARIO)
        self.nivel_mic.grid(row=3, column=0, sticky="w", padx=8)
        ctk.CTkLabel(
            self.app, text="Ctrl + Alt + J para abrir  ·  Encerre pela bandeja",
            text_color=SECUNDARIO, font=("Segoe UI", 12),
        ).pack(pady=(0, 8))

    def _estado(self, estado: str) -> None:
        self.status.configure(
            text=estado,
            text_color=ESTADOS.get(estado, "#A3A3A3"),
        )

    def _indice_dispositivo_mic(self) -> int | None:
        return self.entradas.get(self.microfone_nome.get())

    def _indice_monitor(self) -> int:
        nome = self.monitor_nome.get()
        try:
            return int(nome.rsplit(" ", 1)[1])
        except (IndexError, ValueError):
            return 1

    def enviar(self) -> None:
        mensagem = self.entrada.get().strip()
        if mensagem and self.live and not self.live.parar.is_set():
            self.live.perguntas.append(mensagem)
            self.entrada.delete(0, "end")
            self.conversa.insert("end", f"Você: {mensagem}\n\n")
            self.conversa.see("end")
        elif mensagem and not self.ocupado:
            self.entrada.delete(0, "end")
            self.iniciar(mensagem)

    def iniciar(
        self,
        mensagem: str,
        imagem: bytes | None = None,
    ) -> None:
        if self.ocupado or not mensagem:
            return

        self.ocupado = True
        self._cancelar_escuta()
        self.cancelamento.clear()
        self.conversa.insert("end", f"Você: {mensagem}\n\n")
        self.conversa.see("end")
        self._estado("Pensando")

        threading.Thread(
            target=self._processar,
            args=(mensagem, imagem),
            daemon=True,
        ).start()

    def _processar(
        self,
        mensagem: str,
        imagem: bytes | None,
    ) -> None:
        try:
            resposta = pensar(
                mensagem,
                imagem,
                cancelamento=self.cancelamento,
            )
            self.eventos.put(("resposta", resposta))
        except TimeoutError:
            self.eventos.put(("cancelado", None))
            self.eventos.put(("pronto", None))
        except Exception as erro:
            self.eventos.put(("erro", str(erro)))
            self.eventos.put(("pronto", None))

    def analisar_tela(self) -> None:
        if self.live and not self.live.parar.is_set():
            self.live.perguntas.append("Analise o código visível e indique o próximo passo para verificá-lo.")
            return
        if self.ocupado:
            return
        permitido = messagebox.askyesno(
            "Privacidade",
            "Autoriza capturar o monitor selecionado "
            "e enviar a imagem ao Gemini?",
        )
        if not permitido:
            return

        def capturar() -> None:
            try:
                imagem = capturar_tela(self._indice_monitor())
                self.iniciar(
                    "Analise meu contexto de estudo. "
                    "Ofereça uma sugestão útil, se houver.",
                    imagem,
                )
            except Exception as erro:
                messagebox.showerror("Erro na captura", str(erro))

        self.app.after(300, capturar)

    def guardar_memoria(self) -> None:
        janela = ctk.CTkInputDialog(
            text="O que deseja guardar?",
            title="Memória do Jarvis",
        )
        texto = janela.get_input()
        if texto and texto.strip():
            salvar_memoria("estudo", texto.strip())
            self.conversa.insert("end", "Memória armazenada.\n\n")
            self.conversa.see("end")

    def interromper_fala(self) -> None:
        if self.live:
            self.live.interromper_fala()
        self.cancelamento_fala.set()
        interromper_fala()

    def _alternar_voz(self) -> None:
        if self.live:
            if self.voz_ativa.get():
                self.live.mudo.clear()
            else:
                self.live.mudo.set()
        if not self.voz_ativa.get():
            self.cancelamento_fala.set()
            interromper_fala()

    def alternar_live(self) -> None:
        if self.live:
            self.live.parar.set()
            self._estado("Encerrando Ao vivo")
            return
        if self.ocupado:
            messagebox.showinfo("Ao vivo", "Aguarde o fim da resposta atual para iniciar o Ao vivo.")
            return
        if not messagebox.askyesno(
            "Jarvis Ao vivo",
            "Compartilhar continuamente o microfone e o monitor selecionado com "
            "o Gemini Live e analisar quadros para dar dicas de código? "
            "Você pode desligar as dicas durante a conversa. O uso está sujeito à cota e "
            "à cobrança do seu projeto. Use fones para evitar eco.",
        ):
            return
        self.microfone_ativo.set(False)
        self.alternar_microfone()
        self.acompanhamento.set(True)
        self.geracao_acompanhamento += 1
        self.iniciativa.retomar()
        self.live_textos.clear()
        self.falha_live = False
        self.live = SessaoAoVivo(self._indice_dispositivo_mic(), self._indice_monitor(),
                                 lambda tipo, valor: self.eventos.put(("live", (tipo, valor))),
                                 saida=self.saidas.get(self.saida_nome.get()))
        if not self.voz_ativa.get():
            self.live.mudo.set()
        self.microfone_nome.configure(state="disabled")
        self.ditado.configure(state="disabled")
        self.monitor_nome.configure(state="disabled")
        self.saida_nome.configure(state="disabled")
        self.previa = ctk.CTkLabel(self.monitor_nome.master, text="", compound="left", padx=8)
        self.ocupado = True
        self.botao_live.configure(text="Encerrar Ao vivo")
        if self.cancelamento_mic is None:
            self._iniciar_conexao_live()
        else:
            self._estado("Liberando microfone")

    def _iniciar_conexao_live(self) -> None:
        if self.live.parar.is_set():
            self._atualizar_live("encerrado", None)
            return
        self._estado("Conectando ao Gemini Live")
        threading.Thread(target=self._processar_live, args=(self.live,), daemon=True).start()

    def _processar_live(self, live: SessaoAoVivo) -> None:
        try:
            asyncio.run(live.executar())
        except Exception as erro:
            if not live.parar.is_set():
                live.emitir("erro", str(erro))
        finally:
            live.emitir("encerrado", None)

    def _atualizar_previa(self) -> None:
        quadro = self.live.ultimo_quadro
        if quadro is None or self.live.parar.is_set():
            self.previa.grid_remove()
            self.ultimo_envio = None
            return
        envio, jpeg = quadro
        if envio != self.ultimo_envio:
            with Image.open(BytesIO(jpeg)) as imagem:
                imagem.draft("RGB", (160, 90))
                imagem.thumbnail((112, 63))
                self.previa.configure(image=ctk.CTkImage(imagem.copy(), size=imagem.size))
            if self.ultimo_envio is None:
                self._estado("Ao vivo")
                self.previa.grid(row=4, column=0, columnspan=2, pady=(0, 6))
            self.ultimo_envio = envio
        idade = int(monotonic() - envio)
        texto = f"Monitor {self.live.monitor} · último envio há {idade} s"
        if self.previa.cget("text") != texto:
            self.previa.configure(text=texto)

    def _atualizar_live(self, tipo, valor) -> None:
        if tipo == "texto":
            if not self.live.parar.is_set():
                autor, trecho = valor
                self.live_textos[autor] = self.live_textos.get(autor, "") + trecho
                self.parcial.configure(text=f"{autor}: {self.live_textos[autor][-120:]}")
                self.parcial.grid(row=2, column=0, columnspan=2, padx=8, sticky="w")
        elif tipo in ("fim_turno", "encerrado"):
            for autor, texto in self.live_textos.items():
                self.conversa.insert("end", f"{autor}: {texto.strip()}\n\n")
            self.conversa.see("end")
            self.live_textos.clear()
            self.parcial.grid_remove()
            if tipo == "encerrado":
                self.geracao_acompanhamento += 1
                self.iniciativa.pausar()
                self.acompanhamento.set(False)
                self.live = None
                self.ultimo_envio = None
                self.previa.destroy()
                self.previa = None
                self.microfone_nome.configure(state="readonly")
                self.ditado.configure(state="normal")
                self.monitor_nome.configure(state="readonly")
                self.saida_nome.configure(state="readonly")
                self.botao_live.configure(text="Iniciar Ao vivo · voz, tela e dicas")
                self._finalizar_resposta()
                if self.falha_live:
                    self._estado("Falha no Ao vivo")
        elif tipo == "estado" and not self.live.parar.is_set():
            self.ultimo_envio = None
            self._estado(valor)
        elif tipo in ("aviso", "erro"):
            if tipo == "erro":
                self.falha_live = True
            self.conversa.insert("end", f"Ao vivo: {valor}\n\n")
            self.conversa.see("end")

    def _falar_resposta(self, texto: str) -> None:
        cancelamento = threading.Event()
        self.cancelamento_fala = cancelamento
        self.falando = True
        self._agendar_escuta()
        self._estado("Falando")

        def reproduzir() -> None:
            try:
                falar(texto, cancelamento=cancelamento)
            except Exception as erro:
                self.eventos.put(("erro", str(erro)))
            finally:
                self.eventos.put(("fala_fim", cancelamento))

        threading.Thread(target=reproduzir, daemon=True).start()

    def alternar_microfone(self) -> None:
        if self.live:
            self.microfone_ativo.set(False)
            return
        if self.microfone_ativo.get():
            self.indice_microfone = self._indice_dispositivo_mic()
            self._agendar_escuta()
        else:
            self._cancelar_escuta()
            if not self.ocupado:
                self._estado_ocioso()

    def _trocar_microfone(self, _nome: str) -> None:
        self.indice_microfone = self._indice_dispositivo_mic()
        self._cancelar_escuta()

    def _cancelar_escuta(self) -> None:
        if self.cancelamento_mic is not None:
            self.cancelamento_mic.set()

    def _agendar_escuta(self) -> None:
        if (
            (self.ocupado and not self.falando)
            or self.cancelamento_mic is not None
            or not self.microfone_ativo.get()
        ):
            return

        cancelamento = threading.Event()
        self.cancelamento_mic = cancelamento
        self.sinal_ditado = None
        if not self.falando:
            self._estado("Escutando")
        threading.Thread(
            target=self._ouvir_microfone,
            args=(self.indice_microfone, cancelamento),
            daemon=True,
        ).start()

    def _ouvir_microfone(self, dispositivo: int | None, cancelamento: threading.Event) -> None:
        texto, erro = None, None
        def medir(dados):
            self.sinal_ditado = monotonic(), pico_pcm(dados)
        try:
            texto = ouvir(device=dispositivo, cancelamento=cancelamento, ao_capturar=medir,
                          ao_iniciar_fala=lambda: self.eventos.put(("inicio_fala", cancelamento)))
        except Exception as falha:
            erro = str(falha)
        self.eventos.put(("microfone_fim", (cancelamento, texto, erro)))

    def _estado_ocioso(self) -> None:
        estado = "Acompanhando estudos" if self.acompanhamento.get() else "Disponível"
        self._estado(estado)
        self._agendar_escuta()

    def alternar_acompanhamento(self) -> None:
        self.geracao_acompanhamento += 1
        if self.acompanhamento.get():
            permitido = self.live or messagebox.askyesno(
                "Acompanhamento inteligente",
                "Autoriza capturas periódicas do monitor "
                "selecionado e o envio das imagens ao Gemini?",
            )
            if not permitido:
                self.acompanhamento.set(False)
                return
            self.iniciativa.monitor = self._indice_monitor()
            self.iniciativa.retomar()
        else:
            self.iniciativa.pausar()
        if not self.ocupado and self.cancelamento_mic is None:
            self._estado_ocioso()

    def _ciclo_acompanhamento(self) -> None:
        quadro = self.live.ultimo_quadro if self.live and not self.live.parar.is_set() else None
        disponivel = (quadro and monotonic() - quadro[0] < 4) if self.live else not self.ocupado
        if self.acompanhamento.get() and disponivel and not self.dica_pendente and self.iniciativa.disponivel():
            self.dica_pendente = True
            if not self.live:
                self.ocupado = True
                self._cancelar_escuta()
                self._estado("Pensando")
            self.iniciativa.monitor = self._indice_monitor()
            geracao = self.geracao_acompanhamento
            threading.Thread(
                target=self._processar_iniciativa,
                args=(geracao, self.live, quadro[1] if quadro else None),
                daemon=True,
            ).start()
        self.app.after(60000, self._ciclo_acompanhamento)

    def _processar_iniciativa(self, geracao, live, imagem) -> None:
        sugestao = erro = None
        try:
            sugestao = self.iniciativa.analisar(imagem)
        except TimeoutError:
            pass
        except Exception as falha:
            erro = str(falha)
        self.eventos.put(("iniciativa", (geracao, live, sugestao, erro)))

    def _mostrar_resposta(self, texto: str) -> None:
        self.conversa.insert("end", f"Jarvis: {texto}\n\n")
        self.conversa.see("end")
        if self.voz_ativa.get():
            self._falar_resposta(texto)
        else:
            self._finalizar_resposta()

    def _finalizar_resposta(self) -> None:
        self.ocupado = False
        self._estado_ocioso()

    def _atualizar_interface(self) -> None:
        while not self.eventos.empty():
            tipo, valor = self.eventos.get_nowait()

            if tipo == "live":
                self._atualizar_live(*valor)

            elif tipo == "inicio_fala":
                if valor is self.cancelamento_mic and not valor.is_set() and self.falando:
                    self.cancelamento_fala.set()
                    self._estado("Escutando")

            elif tipo == "fala_fim":
                if self.falando and valor is self.cancelamento_fala:
                    self.falando = False
                    self._finalizar_resposta()

            elif tipo == "microfone_fim":
                cancelamento, texto, erro = valor
                self.cancelamento_mic = None
                if self.live:
                    self._iniciar_conexao_live()
                    continue
                if not cancelamento.is_set() and self.microfone_ativo.get():
                    if erro is not None:
                        self.microfone_ativo.set(False)
                        self.eventos.put(("erro", erro))
                    elif texto:
                        if self.falando:
                            self.cancelamento_fala.set()
                            self.falando = False
                            self.ocupado = False
                        self.iniciar(texto)
                self._agendar_escuta()

            elif tipo == "atalho":
                self.app.deiconify()
                self.app.lift()
                self.entrada.focus_set()

            elif tipo == "resposta":
                self._mostrar_resposta(valor)

            elif tipo == "iniciativa":
                geracao, live, sugestao, erro = valor
                self.dica_pendente = False
                vigente = geracao == self.geracao_acompanhamento and self.acompanhamento.get()
                if vigente and erro:
                    self.conversa.insert("end", f"Dicas de código: {erro}\n\n")
                    self.conversa.see("end")
                if vigente and sugestao:
                    if live:
                        if self.live is live and not live.parar.is_set():
                            self.conversa.insert("end", f"Dica: {sugestao}\n\n")
                            self.conversa.see("end")
                    else:
                        self._mostrar_resposta(sugestao)
                elif not live:
                    self._finalizar_resposta()

            elif tipo == "erro":
                self.conversa.insert("end", f"Erro: {valor}\n\n")
                self.conversa.see("end")
                self._estado("Desconectado")

            elif tipo == "cancelado":
                self.conversa.insert("end", "Operação cancelada.\n\n")

            elif tipo == "pronto":
                self._finalizar_resposta()

        if self.live:
            self._atualizar_previa()
        self._atualizar_nivel()
        self.app.after(100, self._atualizar_interface)

    def _atualizar_nivel(self):
        sinal = self.live.sinal if self.live else self.sinal_ditado
        if self.live and self.live.microfone_indisponivel:
            texto = "Microfone indisponível"
        elif not self.live and not self.microfone_ativo.get():
            texto = "Microfone desligado"
        elif sinal is None or monotonic() - sinal[0] > 1:
            texto = "Mic · aguardando áudio"
        elif (self.live and self.live.inicio_sinal_fraco is not None
              and sinal[0] - self.live.inicio_sinal_fraco >= 3):
            texto = "Mic · sinal quase nulo"
        elif sinal[1]:
            texto = f"Mic · {20 * log10(sinal[1] / 32768):.0f} dBFS"
        else:
            texto = "Mic · silêncio digital"
        if self.nivel_mic.cget("text") != texto:
            self.nivel_mic.configure(text=texto)

    def _configurar_tray(self) -> None:
        self.tray_eventos = queue.Queue()
        iniciar_bandeja(self.tray_eventos)
        self.app.after(200, self._processar_tray)

    def _configurar_atalho_global(self) -> None:
        def aguardar_atalho() -> None:
            registrado = ctypes.windll.user32.RegisterHotKey(
                None,
                1,
                0x0002 | 0x0004,
                0x4A,
            )
            if not registrado:
                return

            class MSG(ctypes.Structure):
                _fields_ = [
                    ("hwnd", ctypes.c_void_p),
                    ("message", ctypes.c_uint),
                    ("wParam", ctypes.c_size_t),
                    ("lParam", ctypes.c_ssize_t),
                    ("time", ctypes.c_ulong),
                    ("pt", ctypes.c_long * 2),
                    ("lPrivate", ctypes.c_ulong),
                ]

            mensagem = MSG()
            try:
                while ctypes.windll.user32.GetMessageW(
                    ctypes.byref(mensagem),
                    None,
                    0,
                    0,
                ) > 0:
                    if mensagem.message == 0x0312 and mensagem.wParam == 1:
                        self.eventos.put(("atalho", None))
            finally:
                ctypes.windll.user32.UnregisterHotKey(None, 1)

        threading.Thread(
            target=aguardar_atalho,
            daemon=True,
        ).start()

    def _processar_tray(self) -> None:
        while not self.tray_eventos.empty():
            tipo, valor = self.tray_eventos.get()
            if tipo == "abrir_janela":
                self.app.deiconify()
                self.app.lift()
            elif tipo == "pausar_mentor":
                if self.live:
                    self.live.parar.set()
                self.cancelamento.set()
                self.microfone_ativo.set(False)
                self.alternar_microfone()
                self.interromper_fala()
                self.acompanhamento.set(False)
                self.alternar_acompanhamento()
                if not self.ocupado:
                    self._estado("Pausado")
            elif tipo == "encerrar":
                if self.live:
                    self.live.parar.set()
                self.cancelamento.set()
                self._cancelar_escuta()
                self.interromper_fala()
                self.iniciativa.pausar()
                self.app.destroy()
                return
        self.app.after(200, self._processar_tray)

    def executar(self) -> None:
        self.app.mainloop()


def main() -> None:
    try:
        mutex = garantir_instancia_unica()
    except RuntimeError as erro:
        messagebox.showerror("Jarvis", str(erro))
        return

    if mutex is None:
        user32 = ctypes.WinDLL("user32")
        user32.FindWindowW.argtypes = (ctypes.c_wchar_p, ctypes.c_wchar_p)
        user32.FindWindowW.restype = ctypes.c_void_p
        user32.ShowWindow.argtypes = (ctypes.c_void_p, ctypes.c_int)
        user32.SetForegroundWindow.argtypes = (ctypes.c_void_p,)
        janela = user32.FindWindowW(None, "Jarvis")
        if janela:
            user32.ShowWindow(janela, 9)
            user32.SetForegroundWindow(janela)
        return

    try:
        MentorInterface().executar()
    finally:
        kernel = ctypes.WinDLL("kernel32")
        kernel.CloseHandle.argtypes = (ctypes.c_void_p,)
        kernel.CloseHandle(mutex)


if __name__ == "__main__":
    main()
