"""Punto de entrada del worker del agente LiveKit.

Ejecutar con:
    python -m agent.main dev
"""

from __future__ import annotations

import asyncio
import itertools
import json
import logging
import os
import uuid
from collections.abc import AsyncIterable

from dotenv import load_dotenv
from livekit import rtc
from livekit.agents import Agent, AgentSession, JobContext, ModelSettings, WorkerOptions, cli
from livekit.agents.llm import ChatMessage
from livekit.plugins import deepgram, langchain as lk_langchain, silero

from .debtors import get_debtor
from .graph import compile_graph
from .parallel_tts import ParallelSentenceStreamAdapter

load_dotenv()
logger = logging.getLogger("apex-agent")
logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))


_GRAPH = compile_graph()


def _parse_room_metadata(raw: str | None) -> dict:
    if not raw:
        return {}
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        logger.warning("Los metadatos de la sala no eran JSON válido: %r", raw)
        return {}


def _build_tts():
    """Gemini 3.1 Flash TTS mediante Vertex AI Express Mode. Sin respaldo.

    Por qué Vertex (no AI Studio): AI Studio limita el modelo TTS preview a
    100 solicitudes/día en el plan gratuito y se agota en una sola demo.
    Por qué Express Mode: una única API key (formato `AQ.*`) autentica
    contra Vertex AI sin un JSON de cuenta de servicio ni proyecto de GCP —
    perfecto para un entorno de desarrollo en una sola máquina.

    El `GeminiTTS` del plugin de LiveKit no soporta Express Mode de forma
    nativa (cuando se pasa `vertexai=True` anula `api_key` y espera una
    cuenta de servicio). Lo construimos por su ruta no-vertex para
    satisfacer la validación de autenticación, y luego reemplazamos el
    Client subyacente de `google-genai` por uno de Express Mode. El
    protocolo del Client es el mismo — solo cambia la autenticación — por
    lo que el resto del plugin sigue funcionando.

    Variables de entorno:
        VERTEX_API_KEY        — API key de Vertex AI Express Mode (requerida)
        GEMINI_TTS_MODEL      — por defecto gemini-3.1-flash-tts-preview
        GEMINI_TTS_VOICE      — por defecto Kore
    """
    from google.genai import Client
    from livekit.plugins.google.beta import GeminiTTS

    api_key = os.getenv("VERTEX_API_KEY")
    if not api_key:
        raise RuntimeError(
            "VERTEX_API_KEY no está definida. Proporcione una API key de Vertex AI "
            "Express Mode (formato `AQ.*`) en .env antes de iniciar el worker."
        )

    model = os.getenv("GEMINI_TTS_MODEL", "gemini-3.1-flash-tts-preview")
    voice = os.getenv("GEMINI_TTS_VOICE", "Kore")
    logger.info("TTS: Gemini mediante Vertex AI Express Mode (model=%s, voice=%s)", model, voice)

    # Construir por la ruta de AI Studio (vertexai=False) para que el init
    # del plugin no requiera cuenta de servicio ni proyecto de GCP. Le damos
    # una api_key desechable para cumplir la validación de no vacío, y luego
    # reemplazamos de inmediato el cliente subyacente por uno real de Vertex
    # Express Mode.
    tts_inst = GeminiTTS(
        model=model,
        voice_name=voice,
        api_key="placeholder-replaced-below",
        instructions=(
            "Representante de cobranza cálido y profesional en una llamada "
            "telefónica. Ritmo calmado y sin prisa. Mantén las frases cortas."
        ),
    )
    tts_inst._client = Client(api_key=api_key, vertexai=True)
    tts_inst._opts.vertexai = True
    return tts_inst


class StreamingAgent(Agent):
    """Variante del agente que intercepta el flujo de texto del TTS para publicar la transcripción en vivo.

    El Agent por defecto emite la transcripción del asistente mediante el
    evento `conversation_item_added`, que se dispara *después* de que el
    turno se completó por completo (el TTS terminó de reproducirse). Eso
    garantiza que el registro de la UI vaya detrás de la voz. Aquí, en
    cambio, interceptamos cada delta de texto en su camino al nodo TTS y
    publicamos un frame `transcript_delta` en el instante en que llega.
    """

    def __init__(self, *, instructions: str, on_delta) -> None:
        super().__init__(instructions=instructions)
        self._on_delta = on_delta

    async def tts_node(
        self, text: AsyncIterable[str], model_settings: ModelSettings
    ) -> AsyncIterable[rtc.AudioFrame]:
        msg_id = f"AG_{uuid.uuid4().hex[:10]}"
        on_delta = self._on_delta

        async def _tap(stream: AsyncIterable[str]) -> AsyncIterable[str]:
            async for chunk in stream:
                if chunk:
                    on_delta(msg_id, chunk, False)
                yield chunk
            on_delta(msg_id, "", True)

        async for frame in Agent.default.tts_node(self, _tap(text), model_settings):
            yield frame


async def entrypoint(ctx: JobContext) -> None:
    await ctx.connect()

    metadata = _parse_room_metadata(ctx.room.metadata)
    debtor = get_debtor(metadata.get("debtorId"))
    logger.info("Conectado a la sala %s para el deudor %s", ctx.room.name, debtor["name"])

    session = AgentSession(
        vad=silero.VAD.load(),
        # Los valores por defecto ya favorecen la latencia (no_delay=True,
        # endpointing_ms=25, interim_results=True, vad_events=True). Los
        # fijamos explícitamente para que el comportamiento no cambie si
        # cambian los valores por defecto del plugin.
        stt=deepgram.STT(
            model="nova-3",
            language="en",
            interim_results=True,
            no_delay=True,
            endpointing_ms=25,
            filler_words=False,
        ),
        llm=lk_langchain.LLMAdapter(
            graph=_GRAPH,
            # El modo `custom` significa que solo los payloads escritos
            # explícitamente mediante `get_stream_writer()` llegan al
            # LLMAdapter. Por tanto, las llamadas internas al LLM del nodo
            # de auditoría no pueden filtrarse al TTS — solo los tokens que
            # reenviamos desde el nodo generate.
            stream_mode="custom",
            config={
                "configurable": {"thread_id": ctx.room.name},
            },
        ),
        # Envolver el TTS de Gemini en nuestro adaptador paralelo por frase
        # para que la solicitud synthesize() de la frase N+1 se inicie en
        # cuanto se detecte el límite de frase, en lugar de esperar a que
        # lleguen por completo los frames de audio de la frase N. El audio
        # se sigue emitiendo en orden.
        tts=ParallelSentenceStreamAdapter(tts=_build_tts(), max_parallel=4),
    )

    # Sembrar el CallState de cada sala con el perfil del deudor para que los
    # nodos puedan construir sus prompts de sistema. El checkpointer lo
    # persiste entre turnos.
    graph_config = {"configurable": {"thread_id": ctx.room.name}}
    await _GRAPH.aupdate_state(
        graph_config,
        {"debtor": debtor, "stage": "opening", "verify_attempts": 0},
    )

    # ── infraestructura del canal de datos saliente ───────────────────
    #
    # Cada evento dirigido a la UI lleva un `seq` monotónico. El frontend
    # renderiza por orden de seq y no por orden de llegada de DataReceived,
    # así que los fragmentos emitidos en el mismo milisegundo desde rutas de
    # código distintas (tap del LLM vs conversation_item_added vs auditoría
    # de cumplimiento) nunca se reordenan visualmente.
    seq_counter = itertools.count(1)

    def _publish(payload: dict) -> None:
        payload = {**payload, "seq": next(seq_counter)}

        async def _send() -> None:
            try:
                await ctx.room.local_participant.publish_data(
                    json.dumps(payload).encode("utf-8"),
                    reliable=True,
                )
            except Exception:  # noqa: BLE001
                logger.exception("No se pudo publicar el frame de datos")

        asyncio.create_task(_send())

    def _publish_agent_delta(msg_id: str, delta: str, done: bool) -> None:
        _publish({
            "type": "transcript_delta",
            "role": "agent",
            "id": msg_id,
            "delta": delta,
            "done": done,
        })

    # Publicación del STT del usuario — sintetizamos un id estable por
    # enunciado para que el frontend pueda actualizar la misma burbuja entre
    # resultados parciales y finalizarla con la transcripción final, en
    # lugar de apilar N borradores en gris.
    user_msg_id: dict[str, str | None] = {"id": None}

    def _publish_user_transcript(text: str, is_final: bool) -> None:
        if not text:
            return
        if user_msg_id["id"] is None:
            user_msg_id["id"] = f"US_{uuid.uuid4().hex[:10]}"
        _publish({
            "type": "transcript_delta" if not is_final else "transcript",
            "role": "user",
            "id": user_msg_id["id"],
            "text": text,
            "done": is_final,
        })
        if is_final:
            user_msg_id["id"] = None

    @session.on("user_input_transcribed")
    def _on_user_transcribed(event):  # noqa: ANN001
        text = (getattr(event, "transcript", "") or "").strip()
        if not text:
            return
        _publish_user_transcript(text, bool(getattr(event, "is_final", False)))

    # ── infraestructura del frame de señales ──────────────────────────
    #
    # Tras cada turno el nodo route ha reescrito state.stage y los campos
    # interpretativos (emotion, objection, identity_verified, …). Leemos el
    # checkpointer y publicamos un único frame `signals` para que la UI pueda
    # manejar su cascada de hover y el tinte del orbe a partir de
    # clasificaciones reales y no de heurísticas sobre el texto de la
    # transcripción.
    SIGNAL_KEYS = (
        "stage",
        "identity_verified",
        "verify_attempts",
        "emotion",
        "objection",
        "cease_requested",
        "must_handoff",
    )

    last_signals: dict[str, object] = {}

    async def _publish_signals_if_changed() -> None:
        try:
            snapshot = await _GRAPH.aget_state(graph_config)
        except Exception:  # noqa: BLE001
            logger.exception("No se pudo leer el estado del grafo para las señales")
            return
        values = snapshot.values or {}
        payload = {k: values.get(k) for k in SIGNAL_KEYS}
        # Los booleanos sin definir pasan a False y los enteros a 0 para que
        # el frontend no tenga que tratar como caso especial las claves
        # ausentes.
        payload["identity_verified"] = bool(payload.get("identity_verified") or False)
        payload["cease_requested"] = bool(payload.get("cease_requested") or False)
        payload["must_handoff"] = bool(payload.get("must_handoff") or False)
        payload["verify_attempts"] = int(payload.get("verify_attempts") or 0)
        payload["stage"] = payload.get("stage") or "opening"
        if payload == last_signals:
            return
        last_signals.update(payload)
        _publish({"type": "signals", **payload})

    @session.on("conversation_item_added")
    def _on_item(event):  # noqa: ANN001 — el payload del evento de livekit es dinámico
        item = event.item
        if isinstance(item, ChatMessage) and item.role == "assistant":
            # El agente acaba de terminar un turno → route/generate/audit se
            # ejecutaron → state.stage y los campos de lectura están al día.
            # Publicarlos.
            asyncio.create_task(_publish_signals_if_changed())
            return
        # Respaldo para mensajes de sistema (el texto del agente se transmite
        # mediante el tap de tts_node, el del usuario mediante eventos STT).
        if not isinstance(item, ChatMessage) or item.role != "system":
            return
        text = item.text_content
        if not text:
            return
        _publish({
            "type": "transcript",
            "role": "system",
            "id": f"SY_{uuid.uuid4().hex[:10]}",
            "text": text,
            "done": True,
        })

    # El grafo es dueño de la lógica del diálogo; esta instrucción solo
    # enmarca la persona de voz para cualquier comportamiento por defecto
    # que LiveKit pueda invocar fuera del grafo.
    await session.start(
        agent=StreamingAgent(
            instructions=(
                "Eres un representante de cobranza de Apex Solutions que cumple "
                "con la FDCPA. Mantén las respuestas cortas y conversacionales."
            ),
            on_delta=_publish_agent_delta,
        ),
        room=ctx.room,
    )

    # Publicar el frame inicial de señales para que el chip y el orbe salgan
    # de `idle` en cuanto la sala esté activa, no cuando el agente ya haya
    # terminado de hablar.
    await _publish_signals_if_changed()

    await session.generate_reply(
        instructions="Comienza la llamada con el guion de la etapa de apertura."
    )


if __name__ == "__main__":
    cli.run_app(WorkerOptions(entrypoint_fnc=entrypoint))
