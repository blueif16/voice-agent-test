"""Estado de la conversación persistido por el checkpointer de LangGraph por sala de LiveKit.

Refleja el diseño de la Sección 6 del documento de arquitectura verificado: un campo `messages`
con el reducer `add_messages` para el historial de mensajes de LangChain, más
campos de estado de negocio que el checkpointer conserva entre turnos del usuario.
"""

from __future__ import annotations

from typing import Literal, Optional, TypedDict

from langgraph.graph.message import add_messages
from typing_extensions import Annotated


Stage = Literal[
    "opening",
    "verify",
    "explain",
    "route",
    "hardship",
    "dispute",
    "paid",
    "cease",
    "plan",
    "commit",
    "recap",
    "deescalate",
    "handoff",
    "close",
]

Objection = Literal["no_money", "not_mine", "already_paid", "need_proof", "refuse"]
Emotion = Literal["neutral", "confused", "angry", "anxious"]


class DebtorProfile(TypedDict):
    id: str
    name: str
    amount: str
    creditor: str
    ssn_suffix: str
    birth_year: str
    objection_summary: str


class CallState(TypedDict, total=False):
    messages: Annotated[list, add_messages]

    debtor: DebtorProfile

    stage: Stage
    identity_verified: bool
    verify_attempts: int
    debt_disputed: bool
    cease_requested: bool

    objection: Optional[Objection]
    emotion: Emotion

    promised_amount: Optional[float]
    promised_date: Optional[str]

    # Espacio temporal del pipeline por turno.
    candidate: str            # último enunciado crudo del LLM antes del cumplimiento
    compliance_flags: list[str]
    compliance_feedback: str  # se devuelve al generador en una reescritura
    rewrite_count: int
    must_handoff: bool
    final: str                # texto posterior al cumplimiento que dice el LLMAdapter
