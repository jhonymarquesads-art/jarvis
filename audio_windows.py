from contextlib import ExitStack, contextmanager
from threading import Event

import numpy as np
import sounddevice as sd


def dispositivos_audio(entrada=True):
    canal = "max_input_channels" if entrada else "max_output_channels"
    padrao = sd.default.device[0 if entrada else 1]
    dispositivos = sorted(enumerate(sd.query_devices()), key=lambda item: item[0] != padrao)
    nomes = {}
    for indice, dispositivo in dispositivos:
        if dispositivo[canal]:
            nomes.setdefault(dispositivo["name"], indice)
    return nomes


def pico_pcm(dados):
    amostras = np.frombuffer(dados, dtype="<i2")
    return max(abs(int(amostras.min())), abs(int(amostras.max()))) if amostras.size else 0


@contextmanager
def fluxo_audio(indice, entrada, callback):
    canal = "max_input_channels" if entrada else "max_output_channels"
    dispositivos = sd.query_devices()
    if indice is None:
        indice = sd.default.device[0 if entrada else 1]
    tipo = "microfone" if entrada else "saída de áudio"
    if not 0 <= indice < len(dispositivos) or not dispositivos[indice][canal]:
        raise RuntimeError(f"Selecione um dispositivo de {tipo} disponível no Windows.")
    nome = dispositivos[indice]["name"]
    candidatos = [indice] + [i for i, d in enumerate(dispositivos)
                             if i != indice and d["name"] == nome and d[canal]]
    abrir = sd.RawInputStream if entrada else sd.RawOutputStream
    taxa = 16000 if entrada else 24000
    erros = []
    for i in candidatos:
        driver = sd.query_hostapis(dispositivos[i]["hostapi"])["name"]
        ajuste = sd.WasapiSettings(auto_convert=True) if driver == "Windows WASAPI" else None
        iniciou = Event()

        def capturar(*dados):
            callback(*dados)
            if not iniciou.is_set():
                iniciou.set()

        with ExitStack() as pilha:
            try:
                stream = abrir(device=i, channels=1, dtype="int16", samplerate=taxa, blocksize=taxa // 50,
                               extra_settings=ajuste, callback=capturar if entrada else callback)
                pilha.callback(stream.close)
                stream.start()
            except sd.PortAudioError as erro:
                erros.append(f"{driver}: {erro}")
                continue
            if entrada and not iniciou.wait(1):
                erros.append(f"{driver}: o microfone abriu mas não entregou amostras.")
                continue
            yield
            return
    dica = ("Confira o acesso de aplicativos de desktop em Configurações > Privacidade > Microfone."
            if entrada else "Confira o dispositivo de saída nas configurações de som do Windows.")
    raise RuntimeError(f"Falha ao abrir {tipo} {nome}. {dica}\n" + "\n".join(erros))
