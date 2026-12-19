
import pystray
import threading

from PIL import Image, ImageDraw
from pystray import MenuItem


def criar_icone():

    imagem = Image.new(
        "RGBA", (64, 64), (0, 0, 0, 0)
    )

    desenho = ImageDraw.Draw(imagem)

    desenho.ellipse(
        (8, 8, 56, 56),
        outline="#F8883D",
        width=5,
    )

    desenho.ellipse(
        (20, 20, 44, 44),
        fill="#FFC085"
    )

    return imagem


def iniciar_bandeja(eventos):

    def abrir(icon, item):
        eventos.put(("abrir_janela", None))

    def pausar(icon, item):
        eventos.put(("pausar_mentor", None))

    def sair(icon, item):
        eventos.put(("encerrar", None))
        icon.stop()

    icone = pystray.Icon(
        "Jarvis",
        criar_icone(),
        "Jarvis",
        menu=pystray.Menu(
            MenuItem(
                "Abrir Jarvis",
                abrir,
                default=True
            ),
            MenuItem(
                "Pausar microfone e tela",
                pausar
            ),
            MenuItem(
                "Encerrar",
                sair
            )
        )
    )

    threading.Thread(
        target=icone.run,
        daemon=True
    ).start()

    return icone
