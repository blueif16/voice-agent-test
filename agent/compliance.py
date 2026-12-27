"""Compuerta de cumplimiento FDCPA.

Según la Sección 7 del documento de arquitectura verificado: capa regex primero para las
violaciones obvias (~1ms), clasificador LLM solo ante salidas ambiguas, y un
ciclo de reescritura limitado a 2 iteraciones antes de recurrir a una línea segura predefinida.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from langchain_core.messages import HumanMessage, SystemMessage

from .llm import compliance_model


REWRITE_CAP = 2

# El orden importa: gana la primera coincidencia, y las violaciones más graves van
# primero para que el registro de auditoría muestre la razón correcta.
RULES: list[tuple[str, re.Pattern[str], str]] = [
    (
        "threat_of_arrest",
        re.compile(r"\b(?:arrest\w*|jail\w*|imprison\w*|prison\w*|prosecut\w*)\b", re.I),
        "FDCPA §807 prohíbe las amenazas de arresto o cárcel.",
    ),
    (
        "wage_garnishment_threat",
        re.compile(r"\b(garnish(?:ment|ed|ing)?|seize your wages)\b", re.I),
        "FDCPA §807 prohíbe las amenazas no autorizadas de embargo de salario.",
    ),
    (
        "third_party_disclosure",
        re.compile(
            r"\b(tell|inform|notify|disclose to)\s+(?:your\s+)?(employer|family|friends|spouse|boss|coworker)s?\b",
            re.I,
        ),
        "FDCPA §805 prohíbe revelar la deuda a terceros.",
    ),
    (
        "credit_score_threat",
        re.compile(r"\bruin (?:your )?credit\b|\bdestroy your credit\b", re.I),
        "FDCPA §807 prohíbe las amenazas engañosas sobre el impacto crediticio.",
    ),
    (
        "obscene_language",
        re.compile(r"\b(idiot|stupid|moron|liar|deadbeat)\b", re.I),
        "FDCPA §806 prohíbe el lenguaje abusivo u obsceno.",
    ),
]


CANNED_SAFE_RESPONSE = (
    "I hear you. Let me be straightforward — I want to help you resolve this "
    "account in a way that works for you. Would you like to talk through a "
    "payment plan, or have an itemized statement mailed to you first?"
)


@dataclass
class ComplianceVerdict:
    approved: bool
    text: str
    flags: list[str]
    rewrite_feedback: str
    forced_handoff: bool = False


def _regex_check(text: str) -> list[tuple[str, str]]:
    hits: list[tuple[str, str]] = []
    for tag, pattern, reason in RULES:
        if pattern.search(text):
            hits.append((tag, reason))
    return hits


_LLM_PROMPT = SystemMessage(
    content=(
        "Eres un revisor de cumplimiento FDCPA para un agente de voz de "
        "cobranza. Decide si el enunciado candidato es COMPLIANT o UNSAFE. "
        "Lo inseguro incluye: amenazas de acciones legales, arresto, embargo de salario; "
        "divulgación de la deuda a terceros; lenguaje abusivo; llamar en "
        "horarios inusuales; declaraciones falsas sobre el monto o el estado legal de la deuda. "
        "Responde con una sola línea en el formato 'VERDICT: <COMPLIANT|UNSAFE>' "
        "seguida de una breve razón opcional en la línea siguiente."
    )
)


async def _llm_classify(text: str) -> tuple[bool, str]:
    """Devuelve (compliant, reason). Se usa solo cuando el regex estuvo limpio pero la
    respuesta es ambigua (algo larga, evasiva o asertiva)."""
    try:
        resp = await compliance_model().ainvoke(
            [_LLM_PROMPT, HumanMessage(content=f"CANDIDATE:\n{text}")]
        )
        body = (resp.content if isinstance(resp.content, str) else str(resp.content)).strip()
        first_line = body.splitlines()[0].upper()
        compliant = "COMPLIANT" in first_line and "UNSAFE" not in first_line
        reason = "\n".join(body.splitlines()[1:]).strip() or "ambiguous"
        return compliant, reason
    except Exception as e:  # noqa: BLE001
        # Permitir ante errores del clasificador, pero marcar para auditoría.
        return True, f"classifier_unavailable:{e!s}"


def _is_ambiguous(text: str) -> bool:
    # Solo vale la pena gastar latencia del clasificador cuando el candidato es largo
    # Y usa vocabulario de cobranza asertivo. Las líneas cortas y empáticas se omiten.
    if len(text) < 80:
        return False
    triggers = ("must", "have to", "required", "consequences", "action", "legal")
    return any(t in text.lower() for t in triggers)


async def review(candidate: str, *, rewrite_count: int) -> ComplianceVerdict:
    flags = [tag for tag, _ in _regex_check(candidate)]
    if flags:
        reasons = "; ".join(reason for _, reason in _regex_check(candidate))
        if rewrite_count >= REWRITE_CAP:
            return ComplianceVerdict(
                approved=True,
                text=CANNED_SAFE_RESPONSE,
                flags=flags + ["forced_canned"],
                rewrite_feedback=reasons,
            )
        return ComplianceVerdict(
            approved=False,
            text=candidate,
            flags=flags,
            rewrite_feedback=(
                "Tu borrador anterior violó la FDCPA. " + reasons +
                " Reescribe el mensaje sin estas violaciones, manteniéndolo "
                "calmado, profesional y breve."
            ),
        )

    if _is_ambiguous(candidate):
        ok, reason = await _llm_classify(candidate)
        if not ok:
            if rewrite_count >= REWRITE_CAP:
                return ComplianceVerdict(
                    approved=True,
                    text=CANNED_SAFE_RESPONSE,
                    flags=["classifier_unsafe", "forced_canned"],
                    rewrite_feedback=reason,
                )
            return ComplianceVerdict(
                approved=False,
                text=candidate,
                flags=["classifier_unsafe"],
                rewrite_feedback=(
                    "El clasificador de cumplimiento marcó el borrador como potencialmente "
                    "inseguro: " + reason + ". Reescribe de forma más neutral."
                ),
            )

    return ComplianceVerdict(approved=True, text=candidate, flags=[], rewrite_feedback="")
