
import json

from google import genai
from prompts import MENTOR_PROMPT
from speaker import falar
from config import GEMINI_MODEL, get_api_key

from memory import (
    inicializar_memoria,
    salvar_memoria,
    recuperar_memorias
)

client = genai.Client(api_key=get_api_key())

inicializar_memoria()

historico = []


def conversar(mensagem):

    memorias = recuperar_memorias()[:20]

    contexto = f"""
    Memórias anteriores:
    {memorias}

    Histórico recente:
    {historico[-10:]}

    Mensagem atual:
    {mensagem}
    """

    resposta = client.models.generate_content(
        model=GEMINI_MODEL,
        config={
            "system_instruction": MENTOR_PROMPT
        },
        contents=contexto
    )

    return resposta.text


def analisar_memoria(mensagem):

    resposta = client.models.generate_content(
        model=GEMINI_MODEL,
        config={
            "response_mime_type": "application/json"
        },
        contents=f"""
        Analise a mensagem abaixo.

        Identifique se existe uma informação
        duradoura e relevante para os estudos.

        Não registre informações íntimas,
        senhas ou dados sensíveis.

        Não invente informações.

        Retorne um JSON neste formato:

        {{
            "salvar": true,
            "tipo": "conhecimento",
            "conteudo": "informação relevante"
        }}

        Se não houver informação relevante,
        retorne salvar como false.

        Mensagem:
        {mensagem}
        """
    )

    dados = json.loads(resposta.text)

    if dados.get("salvar") is True:

        tipo = dados.get("tipo")
        conteudo = dados.get("conteudo")

        if not tipo or not conteudo:
            return

        if (tipo, conteudo) in recuperar_memorias():
            return

        print("\nMemória sugerida:", conteudo)

        permissao = input(
            "Guardar memória? (s/n): "
        )

        if permissao.lower().strip() == "s":
            salvar_memoria(tipo, conteudo)
            print("Memória armazenada!")


print("\n===== MENTOR AI =====")
print("Digite 'sair' para encerrar.\n")

falar("Estou disponível para acompanhar seus estudos.")

while True:

    mensagem = input("\nVocê: ").strip()

    if mensagem.lower() == "sair":
        break

    if not mensagem:
        continue

    try:

        resposta = conversar(mensagem)

        print("\nMentor AI:", resposta)

        historico.append({
            "usuario": mensagem,
            "mentor": resposta
        })

        falar(resposta)

        analisar_memoria(mensagem)

    except Exception as erro:

        print("Erro:", erro)

