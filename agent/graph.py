"""Cableado del StateGraph.

Pipeline por turno del usuario:

    START → route → generate → audit → END

`route` es el clasificador aislado (ver `agent/router.py`); se encarga de toda la
interpretación difusa (verificación, objeción, emoción, cese) y escribe la
decisión en el estado. `generate` habla. `audit` ejecuta la verificación
regex de cumplimiento a posteriori.

Un checkpointer `MemorySaver` con clave `thread_id` (el nombre de la sala de LiveKit)
evita que `stage`, `identity_verified`, etc. se reinicien entre turnos del usuario.
"""

from __future__ import annotations

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from .nodes import audit, generate, route
from .state import CallState


def build_graph():
    builder = StateGraph(CallState)
    builder.add_node("route", route)
    builder.add_node("generate", generate)
    builder.add_node("audit", audit)

    builder.add_edge(START, "route")
    builder.add_edge("route", "generate")
    builder.add_edge("generate", "audit")
    builder.add_edge("audit", END)
    return builder


def compile_graph():
    return build_graph().compile(checkpointer=MemorySaver())
