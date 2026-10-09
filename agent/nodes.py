"""Nodos del grafo.

Pipeline por turno del usuario:
    route → generate → audit

`route` es el clasificador aislado de `agent/router.py`. Se encarga de todo
el trabajo de interpretación difusa que antes vivía en helpers con regex —
verificación, detección de objeciones, emoción, cese — y escribe su decisión
en el estado.

`generate` es un nodo puramente de habla: lee la etapa que eligió `route`,
construye un prompt de sistema por etapa sobre un prefijo estable y
cacheable, y transmite los tokens hacia la tubería de LiveKit.

`audit` no cambia respecto a antes — es una verificación de cumplimiento
posterior sobre el enunciado candidato del agente.
"""

from __future__ import annotations

import logging
import time
import uuid
from typing import Any

from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage, HumanMessage, SystemMessage
from langgraph.config import get_stream_writer

from .compliance import review
from .debtors import get_debtor
from .llm import chat_model
from .router import classify_turn
from .state import CallState, DebtorProfile, Stage

_log = logging.getLogger("apex-agent.graph")


# ---------------------------------------------------------------------------
# Funciones auxiliares.
# ---------------------------------------------------------------------------


def _extract_text(content: Any) -> str:
    """Aplana el contenido de un mensaje de LangChain a una cadena simple.

    Gemini 3 con thinking devuelve el contenido como una lista de partes dict
    con la forma `{"type": "text", "text": "...", "extras": {...}}`
    intercaladas con partes de firma de razonamiento. Conservamos solo las
    partes "text". Con `thinking_budget=0` normalmente obtenemos solo una
    cadena, pero mantenemos el manejo de lista de partes para que la ruta
    sea robusta si se reactiva thinking.
    """
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        out: list[str] = []
        for item in content:
            if isinstance(item, dict):
                if item.get("type") == "text" and "text" in item:
                    out.append(str(item["text"]))
                elif "text" in item and "type" not in item:
                    out.append(str(item["text"]))
            elif isinstance(item, str):
                out.append(item)
        return "".join(out).strip()
    return str(content)


def _last_user_text(messages: list[BaseMessage]) -> str:
    for m in reversed(messages):
        if isinstance(m, HumanMessage):
            return _extract_text(m.content)
        role = getattr(m, "type", None) or getattr(m, "role", None)
        if role == "human" or role == "user":
            return _extract_text(getattr(m, "content", "") or "")
    return ""


# ---------------------------------------------------------------------------
# Prompts — acotados por etapa. Primero el prefijo estable (cacheable),
# después la instrucción variable de la etapa.
# ---------------------------------------------------------------------------


_BASE_RULES = """\
Eres un representante de cobranza de Apex Solutions que cumple con la FDCPA.

Reglas absolutas:
- Nunca amenaces con arresto, cárcel, procesamiento judicial o embargo de salario.
- Nunca reveles la deuda a nadie que no sea el deudor verificado.
- Nunca uses lenguaje abusivo, sarcástico o condescendiente.
- Nunca afirmes consecuencias que no puedas cumplir legalmente.

Estilo de voz: cálido pero profesional, frases cortas (una o dos cláusulas),
sin listas con viñetas, sin markdown. Esto es una llamada telefónica.
"""


def _debtor_context(debtor: DebtorProfile) -> str:
    return (
        f"Deudor activo: {debtor['name']}\n"
        f"Saldo pendiente: {debtor['amount']}\n"
        f"Acreedor original: {debtor['creditor']}\n"
        f"Claves de verificación (no las menciones por iniciativa propia): últimos 4 del SSN terminan en "
        f"{debtor['ssn_suffix']}, año de nacimiento {debtor['birth_year']}.\n"
        f"Objeción probable registrada: {debtor['objection_summary']}"
    )


def _stage_instruction(stage: Stage, debtor: DebtorProfile) -> str:
    if stage == "opening":
        return (
            f"Esta es la apertura. Pide hablar con {debtor['name']} por su nombre. "
            "Indica que representas a Apex Solutions y que esta es una "
            "llamada de negocios sobre un asunto financiero personal. NO "
            "menciones aún el monto ni el acreedor original."
        )
    if stage == "verify":
        return (
            "Etapa de verificación. Pide cortésmente a quien llama que confirme "
            "los últimos cuatro dígitos de su SSN o su año de nacimiento para "
            "poder hablar de la cuenta. Si se niega, explica una sola vez el "
            "motivo de privacidad de la FDCPA y ofrece enviar correo físico."
        )
    if stage == "explain":
        return (
            f"Identidad confirmada. Indica brevemente: un saldo pendiente de "
            f"{debtor['amount']}, originalmente acreditado por {debtor['creditor']}, "
            "está actualmente vencido. Pregunta cómo desea resolverlo."
        )
    if stage == "route":
        return (
            "Escucha la objeción o respuesta del deudor y reconócela con una "
            "frase breve y empática antes de continuar."
        )
    if stage == "hardship":
        return (
            "Ruta de dificultad económica. Valida la dificultad en una frase. Ofrece un "
            "acuerdo único con aproximadamente 40 por ciento de descuento, O un plan de "
            "pagos de $100/mes a partir del próximo mes. Pregunta cuál le parece viable."
        )
    if stage == "dispute":
        return (
            "Ruta de disputa. Valida la preocupación. Ofrece una pausa de cobranza de "
            "15 días y un estado de cuenta detallado enviado por correo. Pregunta si eso es "
            "aceptable mientras reúne sus registros."
        )
    if stage == "paid":
        return (
            "Ruta de ya pagado. Agradece que te lo informe y aplica una pausa de "
            "7 días para que llegue el correo. Pide cortésmente un número de "
            "seguimiento o de cheque si lo tiene."
        )
    if stage == "deescalate":
        return (
            "Desescalada. Reconoce su frustración de forma directa y "
            "serena. Baja el ritmo. Haz una pregunta corta y sin presión para "
            "avanzar la conversación."
        )
    if stage == "cease":
        return (
            "Se solicitó cese de contacto. Confirma en una frase que "
            "documentarás la solicitud, dejarás de llamar a este número y "
            "pasarás al correo físico. Luego cierra la llamada con calidez."
        )
    if stage == "plan":
        return (
            "Etapa de plan. Propón un monto y una fecha concretos según la "
            "conversación hasta ahora. Pide al deudor que confirme la cifra."
        )
    if stage == "commit":
        return (
            "Etapa de compromiso. Repite el monto y la fecha acordados, y luego pide "
            "al deudor un compromiso claro de sí o no."
        )
    if stage == "recap":
        return (
            "Etapa de resumen. Resume el acuerdo en dos frases cortas "
            "y agradece al deudor por su tiempo."
        )
    if stage == "handoff":
        return (
            "Ruta de transferencia. Explica cortésmente que no puedes continuar "
            "sin verificación de identidad, recomienda que vuelvan a llamar y "
            "despídete."
        )
    # close
    return (
        "Cierra la llamada con calidez en una frase corta. No introduzcas "
        "temas nuevos."
    )


def _build_system_prompt(state: CallState, debtor: DebtorProfile, stage: Stage) -> SystemMessage:
    # Prefijo estable (cacheable por Gemini): reglas + registro del deudor.
    # Idéntico en cada turno de una llamada, así que el cacheo de prefijo
    # mantiene constante el costo de tokens de entrada a medida que crece la
    # conversación.
    stable_prefix = "\n\n".join([_BASE_RULES, _debtor_context(debtor)])
    # Sufijo variable: cambia según la etapa.
    variable_suffix = "\n\n".join([
        f"Etapa actual: {stage}.",
        _stage_instruction(stage, debtor),
    ])
    feedback = state.get("compliance_feedback")
    if feedback:
        variable_suffix += f"\n\nRetroalimentación de cumplimiento sobre tu borrador anterior: {feedback}"
    return SystemMessage(content=f"{stable_prefix}\n\n---\n\n{variable_suffix}")


# ---------------------------------------------------------------------------
# Nodos.
# ---------------------------------------------------------------------------


async def route(state: CallState) -> dict[str, Any]:
    """Clasifica el último turno del usuario y actualiza el estado de enrutamiento.

    Es el único lugar que interpreta la entrada del usuario. Llama al modelo
    router aislado (sin historial, un solo enunciado) y escribe la decisión
    en el estado para que `generate` la lea como un campo tipado en lugar de
    recalcular algo con regex.
    """
    debtor = state.get("debtor") or get_debtor(None)
    messages = state.get("messages", [])
    user_text = _last_user_text(messages)
    has_spoken = any(isinstance(m, AIMessage) for m in messages)
    current_stage: Stage = state.get("stage") or "opening"

    # Primer turno: el agente aún no ha hablado. No hay enunciado del usuario
    # que clasificar. Se omite por completo la llamada al LLM — opening es la
    # única opción válida.
    if not has_spoken:
        return {
            "stage": "opening",
            "objection": state.get("objection"),
            "emotion": state.get("emotion") or "neutral",
        }

    route_decision = await classify_turn(
        debtor=debtor,
        current_stage=current_stage,
        identity_verified=bool(state.get("identity_verified", False)),
        verify_attempts=int(state.get("verify_attempts", 0)),
        cease_requested=bool(state.get("cease_requested", False)),
        has_spoken=has_spoken,
        user_utterance=user_text,
    )

    # Estado persistente: una vez verificado, sigue verificado. Una vez solicitado el cese, sigue solicitado.
    identity_verified = bool(state.get("identity_verified", False)) or route_decision.verification_provided_now
    cease_requested = bool(state.get("cease_requested", False)) or route_decision.wants_cease

    # Cease anula la etapa elegida por el router como red de seguridad — el
    # derecho absoluto de la FDCPA se respeta aunque el LLM enrute mal.
    next_stage: Stage = "cease" if route_decision.wants_cease else route_decision.next_stage  # type: ignore[assignment]

    # Verify_attempts: se incrementa solo si vamos a pedir verificación y la
    # identidad aún no está establecida. Es el único contador — el router no
    # lo gestiona.
    verify_attempts = int(state.get("verify_attempts", 0))
    if next_stage == "verify" and not identity_verified:
        verify_attempts += 1

    # Escalar automáticamente a handoff si el contador de verificación se
    # dispara y el LLM no enrutó ya hacia allí.
    if (
        not identity_verified
        and not cease_requested
        and verify_attempts >= 3
        and next_stage == "verify"
    ):
        next_stage = "handoff"

    return {
        "stage": next_stage,
        "identity_verified": identity_verified,
        "cease_requested": cease_requested,
        "verify_attempts": verify_attempts,
        "objection": route_decision.objection or state.get("objection"),
        "emotion": route_decision.emotion,
        "must_handoff": next_stage == "handoff",
    }


async def generate(state: CallState) -> dict[str, Any]:
    """Habla el siguiente turno usando la etapa que eligió el router."""
    debtor = state.get("debtor") or get_debtor(None)
    stage: Stage = state.get("stage") or "opening"

    sys_msg = _build_system_prompt(state, debtor, stage)
    history = [m for m in state.get("messages", []) if not isinstance(m, SystemMessage)]
    if not history:
        # Gemini requiere contenido de usuario no vacío. El primerísimo turno
        # (el agente abre la llamada antes de que el deudor diga algo) necesita un marcador.
        history = [HumanMessage(content="(La llamada acaba de conectarse. Comienza con la línea de apertura.)")]

    # Transmitir tokens desde Gemini y reenviar cada uno al LLMAdapter por el
    # canal de stream custom de LangGraph. Ejecutar el grafo en
    # stream_mode="custom" significa que solo los payloads que escribimos aquí
    # llegan a LiveKit — las llamadas internas al LLM del router y de audit no
    # pueden filtrarse al TTS. Se reutiliza un único id de mensaje estable
    # para cada fragmento, de modo que la tubería de LiveKit los agrupe en un
    # solo enunciado del asistente.
    writer = get_stream_writer()
    msg_id = f"LC_{uuid.uuid4().hex[:10]}"
    chunks: list[str] = []
    started = time.perf_counter()
    first_token_ms: float | None = None

    async for chunk in chat_model().astream([sys_msg, *history]):
        delta = _extract_text(chunk.content)
        if not delta:
            continue
        if first_token_ms is None:
            first_token_ms = (time.perf_counter() - started) * 1000
        chunks.append(delta)
        # AIMessageChunk conserva `id` a través de LLMAdapter._to_chat_chunk, así
        # que el ChatChunk de LiveKit hereda nuestro msg_id estable.
        writer(AIMessageChunk(content=delta, id=msg_id))

    text = "".join(chunks).strip()
    _log.info(
        "[generate] stage=%s len=%d first_token_ms=%.0f total_ms=%.0f",
        stage, len(text),
        first_token_ms or -1,
        (time.perf_counter() - started) * 1000,
    )

    return {
        "messages": [AIMessage(content=text, id=msg_id)],
        "candidate": text,
    }


async def audit(state: CallState) -> dict[str, Any]:
    candidate = state.get("candidate", "")
    if not candidate:
        return {}
    verdict = await review(candidate, rewrite_count=state.get("rewrite_count", 0))
    return {
        "compliance_flags": verdict.flags,
        "final": verdict.text,
        "compliance_feedback": verdict.rewrite_feedback if not verdict.approved else "",
    }
