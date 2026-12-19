from __future__ import annotations

import initiative


def test_iniciativa_permanece_silenciosa_quando_pausada(monkeypatch):
    instancia = initiative.Iniciativa()
    instancia.pausar()

    chamadas = []
    monkeypatch.setattr(
        initiative,
        "capturar_tela",
        lambda monitor: chamadas.append(monitor) or b"imagem",
    )

    assert instancia.analisar() is None
    assert chamadas == []


def test_dica_analisa_quadro_compartilhado_e_ignora_repeticao(monkeypatch):
    instancia = initiative.Iniciativa()
    chamadas = []
    def pensar(mensagem, imagem, cancelamento):
        chamadas.append((imagem, cancelamento))
        return "Confira o nome da variável."

    monkeypatch.setattr(initiative, "pensar", pensar)
    instancia.intervalo_minimo = 0
    assert instancia.analisar(b"quadro ao vivo") == "Confira o nome da variável."
    assert instancia.analisar(b"quadro ao vivo") is None
    assert chamadas == [(b"quadro ao vivo", instancia.cancelamento)]
