
from __future__ import annotations

import threading
from google import genai
from google.genai import types

from config import GEMINI_MODEL, get_api_key
from prompts import MENTOR_PROMPT
from memory import (
    inicializar_memoria,
)
from memory_search import buscar_memorias

inicializar_memoria()

_historico: list[dict[str, str]] = []
_historico_trava = threading.Lock()
_cliente = None
_cliente_trava = threading.Lock()


def _obter_cliente():
    global _cliente
    if _cliente is not None:
        return _cliente

    with _cliente_trava:
        if _cliente is None:
            _cliente = genai.Client(api_key=get_api_key())
    return _cliente


def _historico_recente() -> list[dict[str, str]]:
    with _historico_trava:
        return list(_historico[-8:])


def pensar(
    mensagem: str,
    imagem: bytes | None = None,
    cancelamento: threading.Event | None = None,
) -> str:
    if cancelamento is not None and cancelamento.is_set():
        raise TimeoutError("Operação cancelada.")

    mensagem = mensagem.strip()
    if not mensagem:
        raise ValueError("A mensagem não pode estar vazia.")

    memorias = buscar_memorias(
        f"{mensagem}\n"
        + "\n".join(
            item["usuario"] + " " + item["mentor"]
            for item in _historico_recente()
        ),
        limite=8,
    )

    contexto = f"""
Memórias anteriores relevantes:
{memorias}

Conversas recentes:
{_historico_recente()}

Mensagem atual:
{mensagem}

Responda naturalmente e de forma breve.
Faça sugestões sem dar ordens.
Não invente informações.
Não invente memórias.
"""

    conteudo: list[str | types.Part] = [contexto]
    if imagem is not None:
        conteudo.append(
            types.Part.from_bytes(
                data=imagem,
                mime_type="image/jpeg",
            )
        )

    if cancelamento is not None and cancelamento.is_set():
        raise TimeoutError("Operação cancelada.")

    resposta = _obter_cliente().models.generate_content(
        model=GEMINI_MODEL,
        contents=conteudo,
        config={"system_instruction": MENTOR_PROMPT},
    )

    texto = (getattr(resposta, "text", "") or "").strip()
    if not texto:
        raise RuntimeError("O modelo não retornou texto.")

    if cancelamento is not None and cancelamento.is_set():
        raise TimeoutError("Operação cancelada.")

    with _historico_trava:
        _historico.append({"usuario": mensagem, "mentor": texto})
        if len(_historico) > 12:
            del _historico[:-12]

    return texto
