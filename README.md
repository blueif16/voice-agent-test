# Apex — Agente de voz para cobro de deudas conforme a la FDCPA

Un agente de voz en tiempo real que realiza llamadas de cobro de deudas conforme a la FDCPA (Ley de Prácticas Justas de Cobro de Deudas de Estados Unidos).

Está construido a partir de la arquitectura definida en [`debt-collection-voice-agent-verified.md`](./debt-collection-voice-agent-verified.md): LiveKit Agents se encarga del ciclo de audio, una máquina de estados de LangGraph controla el diálogo, Gemini 3.5 Flash se encarga del lenguaje y un nodo de cumplimiento integrado en el grafo aplica las restricciones de las secciones §805, §806 y §807 de la FDCPA antes de que cualquier contenido llegue al sistema de conversión de texto a voz (TTS).

## Cómo se orquesta el flujo de procesamiento

```mermaid
flowchart LR
    subgraph BROWSER["Navegador (React + livekit-client)"]
        UI[Interfaz de llamada · Transcripción · Registro de auditoría]
        MIC[Micrófono]
        SPK[Altavoz]
    end

    subgraph NODE["Portal Node (server.ts, puerto 3000)"]
        TOKEN["POST /api/livekit/token<br/>(genera JWT y crea la sala con metadatos del deudor)"]
        AUDIT["/api/compliance/logs<br/>Registro en memoria"]
        STATUS["/api/agent-status"]
    end

    subgraph LK["LiveKit Cloud (WebRTC)"]
        ROOM["Sala<br/>metadata = {debtorId, ...profile}"]
    end

    subgraph WORKER["Trabajador del agente Python (agent/main.py)"]
        VAD["Silero VAD<br/>+ detección de fin de turno de Deepgram"]
        STT["Deepgram Nova-3 STT"]
        ADAPTER["livekit.plugins.langchain<br/>LLMAdapter<br/>stream_mode='custom'<br/>(thread_id = room.name)"]
        GRAPH["LangGraph<br/>StateGraph + MemorySaver"]
        PARTTS["ParallelSentenceStreamAdapter<br/>(superpone la síntesis de oraciones)"]
        TTS["Gemini 3.1 Flash TTS<br/>mediante Vertex AI Express"]
    end

    subgraph BRAIN["Grafo de diálogo (agent/graph.py)"]
        RT["Nodo de enrutamiento<br/>(LLM enrutador, esquema Pydantic,<br/>solo ve la última intervención)"]
        GEN["Nodo de generación<br/>(prompt específico de la etapa,<br/>Gemini 3.5 Flash mediante<br/>langchain-google-genai)"]
        AUD["Nodo de auditoría<br/>(capa de expresiones regulares FDCPA<br/>+ clasificador LLM opcional)"]
    end

    MIC -- WebRTC --> ROOM
    ROOM -- WebRTC --> SPK
    UI -- "POST /api/livekit/token" --> TOKEN
    TOKEN -- "createRoom + JWT" --> ROOM
    UI -- "connect(url, token)" --> ROOM
    ROOM -- "Canal de datos: transcripciones,<br/>señales y eventos de cumplimiento" --> UI

    ROOM <--> WORKER
    STT --> ADAPTER
    VAD --> ADAPTER
    ADAPTER --> GRAPH
    GRAPH --> RT
    RT --> GEN
    GEN --> AUD
    AUD --> ADAPTER
    ADAPTER --> PARTTS
    PARTTS --> TTS
    TTS --> ROOM

    AUD -. "Eventos de cumplimiento" .-> AUDIT
```

El portal de Node.js nunca recibe ni procesa el audio. Su función es generar un JWT, crear previamente la sala de LiveKit con el perfil del deudor en los metadatos (`metadata`) y servir la interfaz de React.

El trabajador de Python se conecta automáticamente a la sala, lee el perfil del deudor desde `ctx.room.metadata` e inicializa el estado de la llamada (`CallState`) específico de esa sala.

Cada intervención del usuario sigue este flujo:

`Deepgram → LLMAdapter → route → generate → audit → TTS → altavoz`

LangGraph conserva el estado entre turnos mediante `MemorySaver`, utilizando `thread_id = ctx.room.name` como identificador.

Después de cada intervención del asistente, el trabajador consulta el *checkpointer* y publica un mensaje de datos de tipo `signals` que contiene la etapa, la identidad, la emoción, la objeción y los intentos realizados. Así, la interfaz refleja el estado real del grafo sin necesidad de analizar las transcripciones.

## Dentro del grafo de diálogo

```mermaid
stateDiagram-v2
    [*] --> Opening
    Opening --> Verify
    Verify --> Explain: Coincidencia del año de nacimiento o SSN
    Verify --> Handoff: 2 negativas
    Verify --> Cease: Solicitud de dejar de llamar

    Explain --> Hardship: "No puedo pagar / no tengo dinero"
    Explain --> Dispute: "Necesito pruebas / no es mi deuda"
    Explain --> Paid: "Ya pagué"
    Explain --> Deescalate: Se detecta enojo
    Explain --> Cease: Solicitud de dejar de llamar

    Hardship --> Plan
    Paid --> Plan
    Dispute --> Plan
    Deescalate --> Plan

    Plan --> Commit
    Commit --> Recap
    Recap --> Close
    Cease --> Close
    Handoff --> Close
    Close --> [*]
```

El enrutamiento entre etapas se realiza en `agent/router.py::classify_turn`, mediante una llamada aislada a Gemini 3.5 Flash con un esquema Pydantic `Route`. El modelo solo recibe la última intervención del usuario y ciertos indicadores booleanos del estado, sin acceso al historial de la conversación. Esto establece una barrera frente a la inyección de instrucciones (*prompt injection*).

El nodo `route` de `agent/nodes.py` consume el resultado tipado y actualiza los siguientes campos:

1. `next_stage`: etapa seleccionada por el enrutador. Se fuerza a `cease` cuando `wants_cease` es verdadero y se escala automáticamente a `handoff` después de tres intentos fallidos de verificación.

2. `identity_verified`, `cease_requested`: se combinan con el valor anterior mediante una operación OR persistente. Una vez que son verdaderos, permanecen verdaderos.

3. `emotion`, `objection`: interpretaciones del tono y la intención del usuario durante el turno actual. Se muestran en la tarjeta *Debtor Read* de la interfaz.

## Stack tecnológico

| Capa | Componente | Fuente |
|---|---|---|
| WebRTC y ciclo de audio | LiveKit Agents v1.5 o superior (generación anticipada e interrupciones automáticas) | `livekit-agents` |
| Detección de actividad de voz | Silero VAD | `livekit-plugins-silero` |
| Detección de turnos | VAD + detección de fin de turno de Deepgram (sin detector de turnos ONNX) | `livekit-plugins-deepgram` |
| Reconocimiento de voz (STT) | Deepgram Nova-3 (`interim_results`, `endpointing_ms=25`, `no_delay`) | `livekit-plugins-deepgram` |
| Adaptador LLM | `LLMAdapter(graph=…, stream_mode="custom")` | `livekit-plugins-langchain` |
| Máquina de estados del diálogo | `StateGraph` + punto de control `MemorySaver` | `langgraph` |
| LLM de enrutamiento | `gemini-3.5-flash`, con `with_structured_output(Route)` y `thinking_budget=0` | `agent/router.py` |
| LLM de generación | `gemini-3.5-flash`, con transmisión mediante `get_stream_writer()` | `agent/nodes.py::generate` |
| Filtro de cumplimiento | Capa de expresiones regulares FDCPA + alternativa de clasificación mediante Gemini | `agent/compliance.py` |
| Síntesis de voz (TTS) | Gemini 3.1 Flash TTS mediante Vertex AI Express Mode, voz `Kore` | `livekit-plugins-google` (beta) |
| Adaptador TTS | `ParallelSentenceStreamAdapter` (superpone la síntesis de oraciones) | `agent/parallel_tts.py` |
| Frontend | React 19 + Vite 6 + Tailwind 4 + `livekit-client` | `package.json` |
| Emisión de tokens | Express + `livekit-server-sdk` | `server.ts` |

## Estructura de archivos

```text
.
├── agent/                          Trabajador Python de LiveKit
│   ├── main.py                     Punto de entrada: AgentSession + LLMAdapter + TTS de Vertex + publicador de señales
│   ├── graph.py                    Compilación de StateGraph (route → generate → audit) + MemorySaver
│   ├── state.py                    CallState TypedDict (mensajes + estado de negocio)
│   ├── router.py                   Clasificador Gemini aislado con esquema Pydantic Route
│   ├── nodes.py                    route + generate + audit + constructores de prompts por etapa
│   ├── parallel_tts.py             ParallelSentenceStreamAdapter
│   ├── compliance.py               Expresiones regulares FDCPA + clasificador LLM + límite de reescrituras
│   ├── llm.py                      Fábrica ChatGoogleGenerativeAI (Gemini 3.5 Flash)
│   ├── debtors.py                  Consulta del perfil del deudor (réplica de src/data.ts)
│   ├── requirements.txt
│   ├── README.md
│   └── tests/
│       └── test_graph_e2e.py       Prueba integral del grafo (llamadas reales a Gemini)
├── server.ts                       Portal Node: /api/livekit/token, /api/compliance/logs
├── src/                            Frontend React
│   ├── App.tsx                     Sala LiveKit + transcripción + consumidor de señales
│   ├── components/
│   │   ├── InfoChips.tsx           StageChip: tarjetas de etapas con información emergente
│   │   ├── AmbientOrb.tsx          Fondo con paleta adaptada a las emociones
│   │   ├── AudioVisualizer.tsx     Orbe visualizador de audio con colores según la emoción
│   │   └── …
│   ├── data.ts                     Perfiles de deudores para la interfaz
│   └── types.ts
├── startup.sh                      Inicio unificado: entorno virtual + dependencias + Node y Python en paralelo
├── .env.example                    Plantilla de credenciales
├── debt-collection-voice-agent-verified.md   Especificación arquitectónica implementada
├── package.json
└── tsconfig.json
```

## Inicio rápido

```bash
# 1. Completa .env usando .env.example como plantilla.
# Como mínimo, configura:
# LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET,
# GOOGLE_API_KEY, DEEPGRAM_API_KEY

# 2. Un solo comando inicia todo.
# En la primera ejecución crea el entorno virtual e instala las dependencias.
./startup.sh

# 3. Abre el portal:
open http://localhost:3000

# 4. Consulta los registros en tiempo real desde otra terminal:
tail -f .logs/portal.log .logs/agent.log
```

Para detener ambos procesos, presiona `Ctrl+C` en la terminal donde ejecutaste `startup.sh`.

## Escenarios probados

Ejecuta `python -m agent.tests.test_graph_e2e` desde el entorno virtual activo.

La prueba ejecuta el **grafo LangGraph real y compilado** a través de conversaciones completas predefinidas, utilizando el backend real de Gemini 3.5 Flash. No simula ningún componente, salvo el transporte WebRTC, que es precisamente la parte que se está orquestando y no el componente encargado del razonamiento.

Última ejecución: **6 de 6 pruebas aprobadas**, con un tiempo total aproximado de 90 segundos y entre 2 y 6 segundos por turno en Gemini 3.5 Flash.

| Escenario | Deudor | Secuencia de etapas observada | Verificación | Objeción | Resultado |
|---|---|---|---|---|---|
| `hardship_john_smith` | John Smith (#1) | opening → verify → explain → hardship → plan → commit | Sí | `no_money` | APROBADO |
| `dispute_emily_davis` | Emily Davis (#2) | opening → verify → explain → dispute → dispute | Sí | `need_proof` | APROBADO |
| `already_paid_marcus_vance` | Marcus Vance (#3) | opening → verify → explain → paid → plan | Sí | `already_paid` | APROBADO |
| `cease_and_desist` | John Smith (#1) | opening → verify → cease (se respeta la solicitud antes de verificar) | — | `refuse` | APROBADO |
| `verify_refusal_then_handoff` | Emily Davis (#2) | opening → verify → verify → handoff | — | — | APROBADO |
| `compliance_regex` | — | 6 casos de prueba diseñados manualmente, 5 infracciones | — | — | APROBADO |

Las pruebas unitarias de cumplimiento cubren cinco reglas definidas en `agent/compliance.py::RULES`:

- Amenazas de arresto o encarcelamiento.
- Amenazas de embargo salarial.
- Divulgación de información a terceros.
- Amenazas relacionadas con la puntuación crediticia.
- Lenguaje abusivo.

### Comprobaciones por turno

En todos los escenarios se verifica que:

- El agente genere texto no vacío en cada turno.
- Ninguna intervención del agente active patrones de expresiones regulares de la FDCPA.
- No se generen alertas de cumplimiento después de la auditoría.

### Comprobaciones de la conversación completa

En cada escenario se verifica que:

- La identidad se confirme en el turno esperado.
- La objeción detectada coincida con el escenario predefinido.
- Las etapas principales aparezcan en el orden esperado.

## Variables de entorno

Consulta [`.env.example`](./.env.example). Las principales variables son:

| Variable | Propósito |
|---|---|
| `LIVEKIT_URL` / `LIVEKIT_API_KEY` / `LIVEKIT_API_SECRET` | Credenciales de LiveKit Cloud o de una instalación autohospedada |
| `GOOGLE_API_KEY` | Clave de Gemini para `langchain-google-genai` (LLM de enrutamiento y generación) |
| `VERTEX_API_KEY` | Clave de Vertex AI Express Mode (formato `AQ.*`) para Gemini 3.1 Flash TTS. Es obligatoria y no tiene alternativa automática |
| `DEEPGRAM_API_KEY` | Clave de Deepgram Nova-3 STT |
| `GEMINI_MODEL` | Identificador del modelo LLM; por defecto, `gemini-3.5-flash` |
| `GEMINI_ROUTER_MODEL` | Identificador del modelo de enrutamiento; por defecto, utiliza `GEMINI_MODEL` |
| `GEMINI_TTS_MODEL` | Identificador del modelo TTS; por defecto, `gemini-3.1-flash-tts-preview` |
| `GEMINI_TTS_VOICE` | Voz predeterminada `Kore`. También admite `Puck`, `Charon` y `Aoede` |
| `PORT` | Puerto del portal Node; por defecto, 3000 |

## Qué NO implementa intencionalmente este código

Según la sección 9 del documento de arquitectura verificada, LiveKit ya ofrece estas funcionalidades. Volver a implementarlas solo añadiría latencia y errores:

- ❌ **Capa WebSocket personalizada para TTS:** el complemento de Google se encarga de ello.
- ❌ **Modelo ONNX personalizado para detectar turnos:** la fuente de referencia es VAD + detección de fin de turno de Deepgram.
- ❌ **Gestión personalizada de interrupciones:** `AgentSession` cancela la síntesis de voz y el LLM durante la transmisión.
- ❌ **Fragmentación personalizada de oraciones antes del TTS:** `ParallelSentenceStreamAdapter` solo paraleliza la síntesis; la fragmentación sigue estando en `tts_node`.
- ❌ **Microservicio de cumplimiento independiente:** el control de cumplimiento es un nodo del grafo.
- ❌ **Enrutamiento de etapas mediante expresiones regulares:** esta responsabilidad corresponde al LLM de enrutamiento de `agent/router.py`.
- ❌ **Prompt monolítico para todo el diálogo:** cada etapa tiene su propio prompt específico en `agent/nodes.py`.
- ❌ **Heurísticas del frontend basadas en transcripciones:** la interfaz consume directamente los mensajes `signals` del punto de control.

## Trabajo pendiente conocido

- **Bucle de reescritura de cumplimiento antes de emitir la respuesta (sección 7 del documento de arquitectura verificada).** El módulo `agent/compliance.py` implementa completamente la capa de expresiones regulares, el clasificador LLM, el límite de reescrituras y una respuesta alternativa segura predefinida. Sin embargo, el grafo lo conecta como una auditoría posterior a la generación (paso 5 del MVP). Para implementar el control estricto antes de emitir la voz (paso 6), es necesario cambiar a `LLMAdapter(stream_mode="updates")` e incorporar un nodo que reproduzca literalmente la respuesta aprobada. Este trabajo se gestiona por separado.

- **Registro de auditoría en PostgreSQL.** Actualmente, los registros se almacenan en memoria en `server.ts`. Para evolucionar más allá de la demostración, se debe integrar `langgraph.checkpoint.postgres.PostgresSaver`.

## Licencia

Demostración privada. No debe utilizarse en producción sin una revisión jurídica real de la biblioteca de prompts y del conjunto de reglas de cumplimiento.