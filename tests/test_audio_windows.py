from contextlib import contextmanager
from threading import Event
from types import SimpleNamespace

import numpy as np

import audio_windows as audio
import listener


def test_usb_alterna_driver_sem_trocar_de_microfone(monkeypatch):
    dispositivos = [
        {"name": nome, "hostapi": i, "max_input_channels": 1}
        for i, nome in enumerate(["USB", "Outro", "USB"])
    ]
    tentativas = []
    fechado = []
    def abrir(device, extra_settings, callback, **kwargs):
        tentativas.append(device)
        if device == 0:
            raise audio.sd.PortAudioError("Falha ao abrir MME")
        assert extra_settings is not None
        return SimpleNamespace(start=lambda: callback(bytes(640), 320, None, None),
                               close=lambda: fechado.append(device))
    monkeypatch.setattr(audio.sd, "RawInputStream", abrir)
    monkeypatch.setattr(audio.sd, "query_devices", lambda: dispositivos)
    monkeypatch.setattr(audio.sd, "query_hostapis", lambda i: {"name": ["MME", "", "Windows WASAPI"][i]})
    with audio.fluxo_audio(0, True, lambda *_: None):
        assert tentativas == [0, 2]
    assert fechado == [2]


def test_ditado_envia_fala_baixa_com_inicio_preservado(monkeypatch):
    # Amplitude abaixo do antigo limiar fixo de 2%.
    fala = np.tile(np.array([-240, 240], dtype="<i2"), 160).tobytes()
    silencio = bytes(len(fala))
    @contextmanager
    def capturar(device, entrada, callback):
        for bloco in (silencio, fala, silencio):
            callback(bloco, 320, None, None)
        yield
    def reconhecer(audio, language):
        assert audio.get_raw_data() == silencio + fala + silencio
        return "teste"
    monkeypatch.setattr(listener, "fluxo_audio", capturar)
    monkeypatch.setattr(listener.reconhecedor, "recognize_google", reconhecer)
    assert listener.ouvir(silencio_segundos=0, cancelamento=Event()) == "teste"
