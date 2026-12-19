
import asyncio
import edge_tts
import pygame
import tempfile
import os
import threading

VOZ = "pt-BR-AntonioNeural"

trava = threading.Lock()
_reproducao_cancelada: threading.Event | None = None


async def gerar_audio(texto, arquivo):

    comunicacao = edge_tts.Communicate(
        texto,
        VOZ,
        rate="+0%"
    )

    await comunicacao.save(arquivo)


def falar(
    mensagem: str,
    cancelamento: threading.Event | None = None,
) -> None:
    if not mensagem:
        return

    global _reproducao_cancelada
    if cancelamento is None:
        cancelamento = threading.Event()
        _reproducao_cancelada = cancelamento

    with trava:
        arquivo = None
        try:
            with tempfile.NamedTemporaryFile(
                suffix=".mp3",
                delete=False,
            ) as temp:
                arquivo = temp.name

            asyncio.run(gerar_audio(mensagem, arquivo))
            if cancelamento.is_set():
                return

            if not pygame.mixer.get_init():
                pygame.mixer.init()

            pygame.mixer.music.load(arquivo)
            pygame.mixer.music.play()

            while pygame.mixer.music.get_busy():
                if cancelamento.is_set():
                    pygame.mixer.music.stop()
                    break
                pygame.time.wait(100)
        finally:
            if pygame.mixer.get_init():
                pygame.mixer.music.stop()
                pygame.mixer.music.unload()
            if arquivo and os.path.exists(arquivo):
                os.remove(arquivo)


def interromper_fala() -> None:
    global _reproducao_cancelada
    if _reproducao_cancelada is not None:
        _reproducao_cancelada.set()
