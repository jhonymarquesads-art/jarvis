
from __future__ import annotations

import sqlite3
import unicodedata
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from shutil import copy2
from collections.abc import Iterator

from config import MEMORY_DB


def _normalizar(texto: str) -> str:
    texto = unicodedata.normalize("NFKC", texto)
    return " ".join(texto.strip().lower().split())


@contextmanager
def _conexao() -> Iterator[sqlite3.Connection]:
    conexao = sqlite3.connect(MEMORY_DB, timeout=10)
    conexao.execute("PRAGMA foreign_keys = ON")
    conexao.execute("PRAGMA busy_timeout = 10000")
    try:
        yield conexao
        conexao.commit()
    except Exception:
        conexao.rollback()
        raise
    finally:
        conexao.close()


def _backup_banco() -> Path | None:
    if not MEMORY_DB.exists():
        return None

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    destino = MEMORY_DB.with_name(f"{MEMORY_DB.stem}_backup_{timestamp}.db")
    copy2(MEMORY_DB, destino)
    return destino


def inicializar_memoria() -> None:
    backup = None

    with _conexao() as conexao:
        conexao.execute(
            """
            CREATE TABLE IF NOT EXISTS memorias (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tipo TEXT NOT NULL,
                conteudo TEXT NOT NULL,
                data_criacao DATETIME DEFAULT CURRENT_TIMESTAMP,
                atualizado_em DATETIME,
                ativo INTEGER NOT NULL DEFAULT 1,
                hash_conteudo TEXT UNIQUE
            )
            """
        )

        colunas = {
            linha[1]
            for linha in conexao.execute("PRAGMA table_info(memorias)")
        }

        precisa_migrar = not {
            "atualizado_em",
            "ativo",
            "hash_conteudo",
        }.issubset(colunas)
        if precisa_migrar:
            backup = _backup_banco()

        if "atualizado_em" not in colunas:
            conexao.execute(
                "ALTER TABLE memorias ADD COLUMN atualizado_em DATETIME"
            )
        if "ativo" not in colunas:
            conexao.execute(
                "ALTER TABLE memorias ADD COLUMN ativo INTEGER NOT NULL DEFAULT 1"
            )
        if "hash_conteudo" not in colunas:
            conexao.execute(
                "ALTER TABLE memorias ADD COLUMN hash_conteudo TEXT"
            )

        linhas = conexao.execute(
            "SELECT id, tipo, conteudo, hash_conteudo "
            "FROM memorias"
        ).fetchall()

        vistos: set[str] = set()
        for id_memoria, tipo, conteudo, hash_existente in linhas:
            hash_conteudo = sha256(
                f"{tipo.strip().lower()}|{_normalizar(conteudo)}".encode(
                    "utf-8"
                )
            ).hexdigest()

            if hash_conteudo in vistos:
                conexao.execute(
                    "DELETE FROM memorias WHERE id = ?",
                    (id_memoria,),
                )
                continue

            vistos.add(hash_conteudo)
            conexao.execute(
                "UPDATE memorias SET hash_conteudo = ? "
                "WHERE id = ?",
                (hash_conteudo, id_memoria),
            )

        conexao.execute(
            "CREATE INDEX IF NOT EXISTS idx_memorias_ativo "
            "ON memorias(ativo, id)"
        )

    if backup:
        # Backup only for the first migration of an existing database.
        pass


def salvar_memoria(tipo: str, conteudo: str) -> int | None:
    tipo = tipo.strip()
    conteudo = conteudo.strip()
    if not tipo or not conteudo:
        raise ValueError("Tipo e conteúdo da memória são obrigatórios.")

    hash_conteudo = sha256(
        f"{tipo.lower()}|{_normalizar(conteudo)}".encode("utf-8")
    ).hexdigest()

    with _conexao() as conexao:
        existente = conexao.execute(
            "SELECT id FROM memorias "
            "WHERE hash_conteudo = ? AND ativo = 1",
            (hash_conteudo,),
        ).fetchone()
        if existente:
            return int(existente[0])

        cursor = conexao.execute(
            """
            INSERT INTO memorias (
                tipo, conteudo, hash_conteudo, atualizado_em
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                tipo,
                conteudo,
                hash_conteudo,
                datetime.now(timezone.utc).isoformat(),
            ),
        )
        return int(cursor.lastrowid)


def recuperar_memorias() -> list[tuple[str, str]]:
    with _conexao() as conexao:
        return [
            (linha[0], linha[1])
            for linha in conexao.execute(
                "SELECT tipo, conteudo FROM memorias "
                "WHERE ativo = 1 "
                "ORDER BY id DESC"
            )
        ]


def editar_memoria(id_memoria: int, conteudo: str) -> bool:
    conteudo = conteudo.strip()
    if not conteudo:
        return False

    with _conexao() as conexao:
        linha = conexao.execute(
            "SELECT tipo FROM memorias "
            "WHERE id = ? AND ativo = 1",
            (id_memoria,),
        ).fetchone()
        if not linha:
            return False

        tipo = linha[0]
        hash_conteudo = sha256(
            f"{tipo.lower()}|{_normalizar(conteudo)}".encode("utf-8")
        ).hexdigest()
        conexao.execute(
            "UPDATE memorias SET conteudo = ?, hash_conteudo = ?, "
            "atualizado_em = ? WHERE id = ?",
            (
                conteudo,
                hash_conteudo,
                datetime.now(timezone.utc).isoformat(),
                id_memoria,
            ),
        )
        return True


def excluir_memoria(id_memoria: int) -> bool:
    with _conexao() as conexao:
        cursor = conexao.execute(
            "UPDATE memorias SET ativo = 0, atualizado_em = ? "
            "WHERE id = ? AND ativo = 1",
            (datetime.now(timezone.utc).isoformat(), id_memoria),
        )
        return cursor.rowcount > 0