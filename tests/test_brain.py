from __future__ import annotations

import threading

import brain


class _Resposta:
    text = "Posso relacionar esse exercício com registradores ARM64."


class _Modelos:
    def generate_content(self, **kwargs):
        assert kwargs["model"] == brain.GEMINI_MODEL
        assert kwargs["contents"]
        assert kwargs["config"]["system_instruction"]
        return _Resposta()


class _Cliente:
    def __init__(self):
        self.models = _Modelos()


def test_pensar_adiciona_resposta_ao_historico_limitado(monkeypatch):
    cliente = _Cliente()
    monkeypatch.setattr(brain, "_cliente", cliente)

    resposta = brain.pensar("Explique essa instrução.")

    assert resposta == _Resposta.text
    assert brain._historico_recente()


def test_pensar_respeita_cancelamento(monkeypatch):
    monkeypatch.setattr(brain, "_cliente", _Cliente())
    cancelamento = threading.Event()
    cancelamento.set()

    try:
        brain.pensar("Cancelar esta resposta.", cancelamento=cancelamento)
    except TimeoutError:
        return

    raise AssertionError("A operação cancelada deveria ter sido rejeitada.")
