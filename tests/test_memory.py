from __future__ import annotations

import tempfile
from pathlib import Path

import config
import memory


def test_salvar_recuperar_e_nao_duplicar_memoria(monkeypatch):
    with tempfile.TemporaryDirectory() as diretorio:
        banco = Path(diretorio) / "memoria.db"
        monkeypatch.setattr(config, "MEMORY_DB", banco)
        monkeypatch.setattr(memory, "MEMORY_DB", banco)

        memory.inicializar_memoria()
        primeiro = memory.salvar_memoria(
            "conhecimento",
            "ARM64 usa instruções A64.",
        )
        segundo = memory.salvar_memoria(
            "conhecimento",
            "  ARM64 usa instruções A64.  ",
        )

        assert primeiro == segundo
        assert memory.recuperar_memorias() == [
            ("conhecimento", "ARM64 usa instruções A64.")
        ]


def test_editar_e_excluir_memoria(monkeypatch):
    with tempfile.TemporaryDirectory() as diretorio:
        banco = Path(diretorio) / "memoria.db"
        monkeypatch.setattr(config, "MEMORY_DB", banco)
        monkeypatch.setattr(memory, "MEMORY_DB", banco)

        memory.inicializar_memoria()
        id_memoria = memory.salvar_memoria("objetivo", "Estudar Linux.")

        assert memory.editar_memoria(id_memoria, "Estudar Linux Kernel.")
        assert memory.recuperar_memorias() == [
            ("objetivo", "Estudar Linux Kernel.")
        ]

        assert memory.excluir_memoria(id_memoria)
        assert memory.recuperar_memorias() == []
