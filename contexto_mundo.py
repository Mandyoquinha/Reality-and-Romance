"""Repertório do mundo real: pesquisa no Google (grounding) em segundo plano e guarda cache.

A pesquisa NUNCA bloqueia a resposta do jogo: roda numa thread separada e o narrador
usa o cache mais recente (TTL de 12h) só para dar repertório atual às falas.
"""

import json
import os
import threading
import time

ARQUIVO_CACHE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "contexto_mundo.json")
TTL_HORAS = 12
_LOCK = threading.Lock()
_EM_ATUALIZACAO = False

_PROMPT_PESQUISA = (
    "Pesquise na internet os assuntos mais quentes de HOJE no Brasil e monte repertório para o narrador de um "
    "reality show: notícias e fofocas de reality shows brasileiros (BBB, A Fazenda, etc.), trends virais, "
    "músicas em alta, gírias e memes do momento. "
    "Responda SOMENTE com até 8 tópicos de uma linha cada, em português, sem links, sem introdução e sem conclusão."
)


def ler_contexto() -> str:
    try:
        with open(ARQUIVO_CACHE, "r", encoding="utf-8") as f:
            dados = json.load(f)
        return str(dados.get("texto") or "").strip()
    except Exception:
        return ""


def precisa_atualizar() -> bool:
    try:
        if not os.path.exists(ARQUIVO_CACHE):
            return True
        idade_segundos = time.time() - os.path.getmtime(ARQUIVO_CACHE)
        return idade_segundos > TTL_HORAS * 3600
    except OSError:
        return True


def salvar_contexto(texto: str) -> None:
    try:
        with open(ARQUIVO_CACHE, "w", encoding="utf-8") as f:
            json.dump(
                {"texto": texto, "gerado_em": time.strftime("%Y-%m-%d %H:%M")},
                f,
                ensure_ascii=False,
            )
    except OSError:
        pass


def pesquisar_contexto(api_key: str) -> str | None:
    from google import genai
    from google.genai import types

    try:
        cliente = genai.Client(api_key=api_key)
        resposta = cliente.models.generate_content(
            model="gemini-2.5-flash",
            contents=_PROMPT_PESQUISA,
            config=types.GenerateContentConfig(
                tools=[types.Tool(google_search=types.GoogleSearch())],
                temperature=1.0,
                max_output_tokens=900,
            ),
        )
        texto = (resposta.text or "").strip()
        return texto if len(texto) > 20 else None
    except Exception:
        return None


def atualizar_em_background(api_key: str | None) -> None:
    global _EM_ATUALIZACAO
    if not api_key or not precisa_atualizar():
        return
    with _LOCK:
        if _EM_ATUALIZACAO:
            return
        _EM_ATUALIZACAO = True

    def _rotina() -> None:
        global _EM_ATUALIZACAO
        try:
            texto = pesquisar_contexto(api_key or "")
            if texto:
                salvar_contexto(texto)
        finally:
            with _LOCK:
                _EM_ATUALIZACAO = False

    threading.Thread(target=_rotina, daemon=True).start()