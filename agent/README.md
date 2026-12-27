# Apex Voice Agent (LiveKit + LangGraph + Gemini)

Worker de Python que se une a las salas de LiveKit generadas por `server.ts` y ejecuta el
grafo de diálogo de cobranza descrito en
`debt-collection-voice-agent-verified.md`.

## Pila tecnológica

| Capa | Componente |
|---|---|
| WebRTC + bucle de audio | LiveKit Agents (Python) con generación preventiva |
| STT | Deepgram Nova-3 (`interim_results`, `endpointing_ms=25`, `no_delay`) |
| VAD | Silero |
| Toma de turnos | VAD + endpointing de Deepgram (sin detector de turnos ONNX) |
| LLM del router | Gemini 3.5 Flash con `with_structured_output(Route)`, `thinking_budget=0` |
| LLM generador | Gemini 3.5 Flash vía `langchain-google-genai`, transmitido con `get_stream_writer()` |
| Lógica de diálogo | LangGraph (`route → generate → audit`) + `MemorySaver` (`thread_id = room.name`) |
| Cumplimiento | Capa regex basada en reglas (`compliance.py`) con auditoría posterior |
| TTS | Gemini 3.1 Flash TTS vía Vertex AI Express Mode, voz="Kore" |
| Adaptador TTS | `ParallelSentenceStreamAdapter` solapa la síntesis a nivel de oración |

## Configuración

```bash
cd agent
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

Entorno requerido (definir en el `.env` de la raíz del repo):

```
LIVEKIT_URL=wss://<your-project>.livekit.cloud
LIVEKIT_API_KEY=...
LIVEKIT_API_SECRET=...
DEEPGRAM_API_KEY=...
GOOGLE_API_KEY=...           # Clave de API de Gemini para router + generador (langchain-google-genai)
VERTEX_API_KEY=AQ...         # Clave de Vertex AI Express Mode para Gemini 3.1 Flash TTS (requerida)
GEMINI_MODEL=gemini-3.5-flash          # anulación opcional
GEMINI_ROUTER_MODEL=gemini-3.5-flash   # anulación opcional (por defecto GEMINI_MODEL)
GEMINI_TTS_MODEL=gemini-3.1-flash-tts-preview  # anulación opcional
GEMINI_TTS_VOICE=Kore                  # anulación opcional
```

## Ejecución

Desde la raíz del repo:

```bash
python -m agent.main dev
```

El worker se conecta a tu proyecto de LiveKit y se despacha automáticamente a las salas
que crea el servidor Node. Los metadatos de la sala llevan `{"debtorId": "1"|"2"|"3"}`,
que el punto de entrada lee para inicializar `CallState.debtor`. Tras cada
turno del asistente, el worker lee el checkpointer de LangGraph y publica un
marco de datos `signals` (stage, identity_verified, verify_attempts, emotion, objection,
cease_requested, must_handoff) para que el frontend refleje el estado del grafo sin
escanear transcripciones.
