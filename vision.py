import hashlib
from io import BytesIO

import mss
from PIL import Image


def listar_monitores() -> list[dict]:
    with mss.mss() as captura:
        return [
            {
                "indice": indice,
                "largura": monitor["width"],
                "altura": monitor["height"],
            }
            for indice, monitor in enumerate(captura.monitors)
            if indice > 0
        ]


def capturar_tela(monitor: int = 1) -> bytes:
    with mss.mss() as captura:
        monitores = captura.monitors
        if not 0 < monitor < len(monitores):
            raise ValueError(f"Monitor {monitor} indisponível. Selecione outro monitor.")
        quadro = captura.grab(monitores[monitor])

    imagem = Image.frombytes("RGB", quadro.size, quadro.bgra, "raw", "BGRX")
    imagem.thumbnail((1600, 900))
    buffer = BytesIO()
    imagem.save(buffer, format="JPEG", quality=85)
    return buffer.getvalue()


def hash_imagem(imagem: bytes) -> str:
    return hashlib.sha256(imagem).hexdigest()


if __name__ == "__main__":

    imagem = capturar_tela()

    print("Captura realizada com sucesso!")
    print("Tamanho:", len(imagem), "bytes")
