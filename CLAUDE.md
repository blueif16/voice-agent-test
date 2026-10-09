# CLAUDE.md — orientación del repositorio

## Resumen en una línea

Agente de voz de dos procesos: un portal Node emite tokens de LiveKit; un worker de Python ejecuta un `AgentSession` cuyo LLM es un LangGraph compilado mediante `LLMAdapter` de `livekit-plugins-langchain`. Especificación: `debt-collection-voice-agent-verified.md`.

## La única regla arquitectónica (no la rompas)

**El grafo es dueño de la lógica del diálogo. LiveKit es dueño del bucle de audio.** Todo lo relativo a "qué debe decir el agente" → un nodo de LangGraph. Todo lo relativo a "cuándo habla el agente" → LiveKit (detección de turnos, interrupción, VAD). Cumplimiento, auditoría, cese de contacto → nodo del grafo, nunca una instrucción en el prompt.

## Dos procesos

- `server.ts` (Node, puerto 3000): `/api/livekit/token` emite un JWT y **precrea** la sala de LiveKit con el JSON del deudor en `room.metadata`. También `/api/agent-status`, `/api/compliance/logs`. Ningún audio pasa por este proceso.
- `agent/main.py` (worker de Python): se une a la sala, lee el deudor de `ctx.room.metadata`, inicializa CallState con `graph.aupdate_state`, luego `AgentSession.start`. Plugins: Silero VAD, Deepgram Nova-3 STT, `LLMAdapter(graph=_GRAPH, stream_mode="custom", config={"configurable": {"thread_id": ctx.room.name}})`, Gemini 3.1 Flash TTS vía Vertex Express envuelto en `ParallelSentenceStreamAdapter`. El turno de palabra es VAD + endpointing de Deepgram — **nunca** agregues `livekit.plugins.turn_detector` (descarga un modelo ONNX local desde HuggingFace).

`thread_id = ctx.room.name` es lo que hace que el checkpointer `MemorySaver` conserve `stage`, `identity_verified`, etc. entre turnos del usuario. Sin él, el agente vuelve a pedir verificación en cada turno.

`stream_mode="custom"` es fundamental: solo los payloads escritos explícitamente mediante `get_stream_writer()` en `generate` llegan al LLMAdapter / TTS. Las llamadas internas al LLM del router y de audit nunca pueden filtrarse a la voz.

## Mapa de archivos

| Archivo | Responsable de |
|---|---|
| `agent/state.py` | `CallState` TypedDict (`messages` con reducer `add_messages` + estado de negocio: `stage`, `identity_verified`, `verify_attempts`, `emotion`, `objection`, `cease_requested`, `must_handoff`) |
| `agent/graph.py` | `build_graph()` (`START → route → generate → audit → END`) + `compile_graph()` (agrega `MemorySaver`) |
| `agent/router.py` | `classify_turn()` — clasificador Gemini aislado y tipado con Pydantic; ve SOLO la última intervención del usuario + los booleanos del estado (frontera estricta contra inyección de prompts); `thinking_budget=0` |
| `agent/nodes.py` | `route` (escribe `stage` + banderas de emoción/objeción/identidad del router), `generate` (llamada a Gemini acotada por etapa, transmite vía `get_stream_writer()`), `audit` (cumplimiento a posteriori), constructores de prompts por etapa, `_extract_text` (aplana el contenido en lista de partes de Gemini-3) |
| `agent/parallel_tts.py` | `ParallelSentenceStreamAdapter` — inicia la síntesis TTS de la oración N+1 mientras el audio de la N aún llega; emite el audio en orden |
| `agent/compliance.py` | `review()` devuelve `ComplianceVerdict`; `RULES` con regex + clasificador LLM opcional; `REWRITE_CAP=2`; `CANNED_SAFE_RESPONSE` |
| `agent/llm.py` | `chat_model()` — `ChatGoogleGenerativeAI(model="gemini-3.5-flash", temperature=1.0)`. La familia Gemini 3 **requiere** temperature=1.0. |
| `agent/debtors.py` | Espejo del lado del servidor de `src/data.ts` — deben mantenerse sincronizados |
| `src/App.tsx` | Ciclo de vida de la sala LiveKit mediante la API imperativa `Room`; escucha `RoomEvent.DataReceived` para los frames `transcript`, `transcript_delta`, `compliance`, `signals`. Mantiene un objeto `Signals` que controla la cascada de StageChip, la lista de verificación FDCPA y el tinte de emoción del orbe |
| `src/components/InfoChips.tsx` | Cascada hover de 3 tarjetas de `StageChip` (Pipeline / Lectura del deudor / Identidad) + `ComplianceChip` + `StackChip` |
| `src/components/AmbientOrb.tsx` y `AudioVisualizer.tsx` | Orbes teñidos por emoción — paleta indexada por `signals.emotion`, persistente durante la escucha |
| `startup.sh` | Entrada unificada: venv + dependencias + libera el puerto + lanzamiento en paralelo + captura SIGINT |
| `agent/tests/test_graph_e2e.py` | Llamadas reales a Gemini. Ejecutar con `python -m agent.tests.test_graph_e2e` desde el venv activo. |

## Trampas que detectó la prueba (no las reintroduzcas)

1. **Gemini rechaza `messages` vacío.** El primer turno (el agente abre) necesita un `HumanMessage` de relleno — ver `agent/nodes.py::generate`.
2. **Gemini 3 devuelve `content` como una lista de dicts de partes** (`[{"type":"text","text":...}, ...]`) cuando el thinking está activo. Pasa siempre por `_extract_text(msg.content)`, nunca `str(msg.content)`.
3. **Límites de palabra en regex:** `\barrest\b` **no** coincide con "arrested". Usa `arrest\w*` para formas flexionadas — ver `RULES[0]` en `agent/compliance.py`.
4. **El cese y desistimiento se respeta en cualquier etapa** (derecho absoluto de la FDCPA) — `route` sobrescribe `next_stage` a `cease` siempre que `wants_cease=True`, antes de cualquier verificación.
5. **Estado persistente vs. fresco.** El router responde "¿ESTA intervención verificó / pidió cese?"; `route` lo combina con OR con las banderas persistentes previas, de modo que lo verificado sigue verificado. Nunca hagas que `next_stage` dependa de `state.get("objection")` (que es el persistente) — ramifica según la `objection` del router para este turno.
6. **Autenticación de Vertex Express.** `VERTEX_API_KEY` es obligatoria. La ruta `vertexai=True` del plugin Gemini TTS espera una cuenta de servicio; `_build_tts` construye el plugin por su ruta de código de AI-Studio con una clave de relleno, y luego reemplaza `tts_inst._client` por un `Client(api_key=…, vertexai=True)` en modo Express. No lo "limpies" pasando `vertexai=True` al constructor — anulará la api_key.

## Convenciones

- Modelo LLM: siempre `gemini-3.5-flash` vía `langchain-google-genai` (env `GOOGLE_API_KEY`, alternativa `GEMINI_API_KEY`).
- TTS: Gemini 3.1 Flash TTS vía Vertex AI Express Mode (`VERTEX_API_KEY`, formato `AQ.*`). Sin alternativa Fish — `_build_tts` lanza error si falta la clave.
- Nunca reintroduzcas Gemini Live / `@google/genai` para voz — el TTS es el plugin Gemini TTS. Ver `_build_tts` en `agent/main.py`.
- Nunca agregues una capa propia de WebSocket / chunker / interrupción — los plugins de LiveKit se encargan (doc de arquitectura verificada §9). El único adaptador propio es `ParallelSentenceStreamAdapter`, que envuelve el plugin TTS para solapar llamadas de síntesis a nivel de oración; no fragmenta ni interrumpe.
- El cumplimiento es un **nodo del grafo**, no un microservicio ni una instrucción de prompt.
- El enrutamiento lo hace el **LLM router**, no regex. `agent/router.py` devuelve un objeto Pydantic `Route`; `agent/nodes.py::route` lo consume y escribe el estado.
- El frontend nunca abre WebSockets crudos; siempre pasa por `livekit-client.Room`.
- El estado de la UI se deriva del frame `signals` (instantánea por turno del checkpointer del grafo), nunca de escanear el texto de la transcripción.

## Ejecución

- Demo completa: `./startup.sh` → portal en `:3000`, logs en `.logs/{portal,agent}.log`.
- Solo prueba del grafo (sin dependencias de LiveKit/audio): `source agent/.venv/bin/activate && python -m agent.tests.test_graph_e2e`.
- Verificación de tipos de frontend + servidor: `npx tsc --noEmit`.

## Al extender

- Nueva etapa → agrégala al literal `Stage` en `agent/state.py` Y al literal `Route.next_stage` en `agent/router.py`, el prompt en `agent/nodes.py::_stage_instruction`, y la ruta esperada en `agent/tests/test_graph_e2e.py`. Columna de UI: actualiza `stageIndex()` en `src/components/InfoChips.tsx` si la nueva etapa no encaja en una columna existente.
- Nueva regla de cumplimiento → agrégala a `RULES` en `agent/compliance.py` con una regex etiquetada + cita FDCPA, luego agrega una fila a `COMPLIANCE_CASES` en la prueba.
- Nuevo deudor → actualiza tanto `agent/debtors.py::DEBTORS` como `src/data.ts::DEBTORS` (y `DEBTOR_PROFILES` en `server.ts`).
- Nuevo campo de estado visible en la UI → agrégalo a `CallState`, a `SIGNAL_KEYS` en `agent/main.py::_publish_signals_if_changed`, y al tipo `Signals` en `src/App.tsx`. No agregues heurísticas sobre la transcripción.
