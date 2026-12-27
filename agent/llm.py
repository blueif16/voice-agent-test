"""Fábrica de Gemini 3.5 Flash.

Gemini 3.5 Flash (`gemini-3.5-flash`, lanzado el 2026-05-19) es el modelo del
nodo speak. La familia Gemini 3 requiere `temperature=1.0` según la guía de Google —
langchain-google-genai establece ese valor por defecto automáticamente, pero lo fijamos aquí
para que el contrato sea explícito.
"""

from __future__ import annotations

import os
from functools import lru_cache

from langchain_core.runnables import Runnable
from langchain_google_genai import ChatGoogleGenerativeAI


# `gemini-3.5-flash` está disponible de forma general en Vertex AI y en la API de Gemini.
DEFAULT_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash")


@lru_cache(maxsize=1)
def chat_model() -> ChatGoogleGenerativeAI:
    # El streaming está habilitado para que el nodo `generate` pueda iterar `astream()` y
    # reenviar cada token al pipe de LiveKit en tiempo real (ver agent/nodes.py
    # y agent/main.py). El problema anterior de doble emisión se evita
    # ejecutando el grafo en `stream_mode="custom"`: solo los payloads escritos
    # explícitamente vía `get_stream_writer()` llegan al LLMAdapter, así que los eventos
    # de callback on_llm_* nunca se filtran al TTS.
    #
    # `thinking_budget=0` desactiva el razonamiento extendido de Gemini 3.x para que el modelo
    # devuelva la respuesta directamente en lugar de transmitir un borrador + pasada final.
    return ChatGoogleGenerativeAI(
        model=DEFAULT_MODEL,
        temperature=1.0,
        max_retries=2,
        thinking_budget=0,
    )


@lru_cache(maxsize=1)
def compliance_model() -> Runnable:
    # Mismo modelo, usado por el nodo de auditoría. Con stream_mode="custom" sus
    # tokens no pueden llegar al TTS (solo lo hacen los payloads de `get_stream_writer`), así que la
    # etiqueta histórica "nostream" ya no es necesaria.
    return ChatGoogleGenerativeAI(
        model=DEFAULT_MODEL,
        temperature=1.0,
        max_retries=2,
        thinking_budget=0,
    )
