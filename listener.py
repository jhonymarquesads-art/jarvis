
from __future__ import annotations

import threading
import time
from collections import deque

import numpy as np
import speech_recognition as sr
from audio_windows import fluxo_audio


FREQUENCIA = 16000

reconhecedor = sr.Recognizer()
reconhecedor.operation_timeout = 8


def ouvir(
    device: int | None = None,
    timeout: float = 12.0,
    silencio_segundos: float = 0.9,
    cancelamento: threading.Event | None = None,
    ao_capturar=None,
    ao_iniciar_fala=None,
) -> str | None:
    """
    Captura apenas enquanto há atividade de voz e encerra após silêncio.
    """
    inicio = time.monotonic()
    inicio_fala: float | None = None
    ultima_voz = time.monotonic()
    capturado = []
    pre_fala = deque(maxlen=12)
    ruido = 0.001

    def callback(indata, frames, tempo, status):
        nonlocal inicio_fala, ultima_voz, ruido
        bloco = bytes(indata)
        if ao_capturar:
            ao_capturar(bloco)
        amostras = np.frombuffer(bloco, dtype="<i2").astype(np.float32) / 32768
        energia = float(np.sqrt(np.mean(np.square(amostras))))
        limiar = max(0.0025, 3 * ruido)

        if inicio_fala is None:
            if energia < limiar:
                pre_fala.append(bloco)
                ruido += 0.03 * (energia - ruido)
                return
            capturado.extend(pre_fala)
            inicio_fala = time.monotonic()
            if ao_iniciar_fala:
                ao_iniciar_fala()

        capturado.append(bloco)
        if energia >= limiar:
            ultima_voz = time.monotonic()

    with fluxo_audio(device, True, callback):
        while cancelamento is None or not cancelamento.is_set():
            agora = time.monotonic()
            if inicio_fala is None:
                if agora - inicio >= timeout:
                    break
            elif agora - ultima_voz >= silencio_segundos or agora - inicio_fala >= timeout:
                break
            time.sleep(0.05)

    if not capturado or (cancelamento is not None and cancelamento.is_set()):
        return None

    audio = sr.AudioData(
        b"".join(capturado),
        FREQUENCIA,
        2,
    )

    try:
        texto = reconhecedor.recognize_google(
            audio,
            language="pt-BR",
        )
        return texto.strip() or None
    except sr.UnknownValueError:
        return None
    except sr.RequestError:
        raise RuntimeError(
            "Reconhecimento de voz indisponível no momento."
        )
