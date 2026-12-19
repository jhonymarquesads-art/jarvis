
import re
import unicodedata

from memory import recuperar_memorias


def normalizar(texto):

    texto = unicodedata.normalize("NFKD", texto)

    texto = "".join(
        c for c in texto
        if not unicodedata.combining(c)
    )

    return texto.lower()


def extrair_palavras(texto):

    palavras = re.findall(
        r"\b\w+\b",
        normalizar(texto)
    )

    ignorar = {
        "para", "como", "uma", "com",
        "que", "por", "isso", "sobre",
        "estou", "meu", "minha"
    }

    return {
        palavra for palavra in palavras
        if len(palavra) > 2
        and palavra not in ignorar
    }


def buscar_memorias(contexto, limite=8):

    palavras_contexto = extrair_palavras(contexto)

    resultados = []

    for tipo, conteudo in recuperar_memorias():

        palavras_memoria = extrair_palavras(conteudo)

        correspondencias = (
            palavras_contexto & palavras_memoria
        )

        pontuacao = len(correspondencias)

        if tipo in ("objetivo", "preferencia"):
            pontuacao += 0.5

        if pontuacao > 0:

            resultados.append(
                (pontuacao, tipo, conteudo)
            )

    resultados.sort(
        key=lambda item: item[0],
        reverse=True
    )

    return [
        (tipo, conteudo)
        for _, tipo, conteudo
        in resultados[:limite]
    ]
