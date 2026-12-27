# Graph Report - C:\Users\USUARIO\OneDrive\Documentos\geincos\bot_livekit\voice-agent-test  (2026-10-08)

## Corpus Check
- Corpus is ~21,009 words - fits in a single context window. You may not need a graph.

## Summary
- 294 nodes · 448 edges · 21 communities (15 shown, 6 thin omitted)
- Extraction: 99% EXTRACTED · 1% INFERRED · 0% AMBIGUOUS · INFERRED: 6 edges (avg confidence: 0.7)
- Token cost: 0 input · 0 output

## Community Hubs (Navigation)
- Frontend App and UI
- Dialogue Agent Backend
- Agent Scenario Tests
- LiveKit Integration Testing
- Agent Runtime and Speech
- Frontend Build Dependencies
- TypeScript Compiler Configuration
- Compliance and LLM Review
- Audio Emotion Components
- API Server and Logs
- Architecture and Signal Flow
- Dialogue Graph Architecture
- Startup Script Lifecycle
- Prompt Injection Routing
- Compliance Audit and FDCPA
- Python Runtime Dependencies
- HTML Application Entry
- Dialogue Generation Node

## God Nodes (most connected - your core abstractions)
1. `run_scenario()` - 18 edges
2. `ScenarioResult` - 17 edges
3. `compilerOptions` - 15 edges
4. `DebtorProfile` - 12 edges
5. `scenario()` - 12 edges
6. `classify_turn()` - 11 edges
7. `generate()` - 10 edges
8. `review()` - 9 edges
9. `get_debtor()` - 9 edges
10. `route()` - 9 edges

## Surprising Connections (you probably didn't know these)
- `Dialogue Logic in Graph, Audio Timing in LiveKit` --references--> `LangGraph Dialogue State Machine`  [EXTRACTED]
  CLAUDE.md → README.md
- `Agent Environment Configuration` --references--> `Python LiveKit Agent Worker`  [EXTRACTED]
  agent/README.md → README.md
- `Dialogue Route Node` --implements--> `Router Prompt-Injection Boundary`  [EXTRACTED]
  README.md → CLAUDE.md
- `audit()` --calls--> `review()`  [EXTRACTED]
  agent/nodes.py → agent/compliance.py
- `run_compliance_unit()` --calls--> `review()`  [EXTRACTED]
  agent/tests/test_graph_e2e.py → agent/compliance.py

## Import Cycles
- None detected.

## Hyperedges (group relationships)
- **Dialogue Turn Flow** — readme_route_node, readme_generate_node, readme_audit_node [EXTRACTED 1.00]

## Communities (21 total, 6 thin omitted)

### Community 0 - "Frontend App and UI"
Cohesion: 0.06
Nodes (34): AgentStatus, App(), ComplianceEvent, decoder, EMPTY_SIGNALS, Objection, Signals, SignalsEvent (+26 more)

### Community 1 - "Dialogue Agent Backend"
Cohesion: 0.10
Nodes (38): get_debtor(), Debtor profile lookup. Kept in sync with src/data.ts on the frontend., build_graph(), compile_graph(), StateGraph wiring. Pipeline per user turn: START → route → generate → audit →…, audit(), _build_system_prompt(), _debtor_context() (+30 more)

### Community 2 - "Agent Scenario Tests"
Cohesion: 0.13
Nodes (31): already_paid_marcus_vance(), already_paid_marcus_wordform(), cease_and_desist(), dispute_emily_davis(), dispute_emily_davis_wordform(), hardship_john_smith(), hardship_john_smith_wordform(), main() (+23 more)

### Community 3 - "LiveKit Integration Testing"
Cohesion: 0.06
Nodes (30): Capture, main(), Programmatically join the LiveKit room and observe what the agent sends. Hits…, dotenv, express, livekit-client, @livekit/components-react, @livekit/components-styles (+22 more)

### Community 4 - "Agent Runtime and Speech"
Cohesion: 0.10
Nodes (21): Agent, _build_tts(), entrypoint(), _parse_room_metadata(), LiveKit agent worker entrypoint. Run with: python -m agent.main dev, Gemini 3.1 Flash TTS via Vertex AI Express Mode. No fallback. Why Vertex (not…, Agent variant that taps the TTS text stream for live transcript publish. The…, StreamingAgent (+13 more)

### Community 5 - "Frontend Build Dependencies"
Cohesion: 0.07
Nodes (26): autoprefixer, esbuild, devDependencies, autoprefixer, esbuild, tailwindcss, tsx, @types/express (+18 more)

### Community 6 - "TypeScript Compiler Configuration"
Cohesion: 0.11
Nodes (18): DOM, DOM.Iterable, ES2022, compilerOptions, allowImportingTsExtensions, allowJs, experimentalDecorators, isolatedModules (+10 more)

### Community 7 - "Compliance and LLM Review"
Cohesion: 0.22
Nodes (12): ComplianceVerdict, _is_ambiguous(), _llm_classify(), FDCPA compliance gate. Per Section 7 of the verified architecture doc: rule-…, Returns (compliant, reason). Used only when regex was clean but the response is…, _regex_check(), review(), chat_model() (+4 more)

### Community 8 - "Audio Emotion Components"
Cohesion: 0.22
Nodes (9): Emotion, AmbientOrb(), AmbientOrbProps, EMOTION_PALETTE, OrbMood, AudioVisualizer(), AudioVisualizerProps, EMOTION_PAINTS (+1 more)

### Community 9 - "API Server and Logs"
Cohesion: 0.33
Nodes (6): app, complianceLogs, DEBTOR_PROFILES, liveKitConfigured(), livekitHttpUrl, startServer()

### Community 10 - "Architecture and Signal Flow"
Cohesion: 0.33
Nodes (6): Agent Environment Configuration, CallState, LiveKit Room and Debtor Metadata, Python LiveKit Agent Worker, React Frontend, Signals Data Frame

### Community 11 - "Dialogue Graph Architecture"
Cohesion: 0.67
Nodes (3): Dialogue Logic in Graph, Audio Timing in LiveKit, Integrated Compliance Node, LangGraph Dialogue State Machine

## Knowledge Gaps
- **80 isolated node(s):** `name`, `private`, `version`, `type`, `dev` (+75 more)
  These have ≤1 connection - possible missing edges or undocumented components.
- **6 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `dependencies` connect `LiveKit Integration Testing` to `Frontend Build Dependencies`?**
  _High betweenness centrality (0.172) - this node is a cross-community bridge._
- **Why does `dotenv` connect `LiveKit Integration Testing` to `Agent Scenario Tests`, `Agent Runtime and Speech`?**
  _High betweenness centrality (0.171) - this node is a cross-community bridge._
- **What connects `name`, `private`, `version` to the rest of the system?**
  _80 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `Frontend App and UI` be split into smaller, more focused modules?**
  _Cohesion score 0.05513784461152882 - nodes in this community are weakly interconnected._
- **Should `Dialogue Agent Backend` be split into smaller, more focused modules?**
  _Cohesion score 0.10077519379844961 - nodes in this community are weakly interconnected._
- **Should `Agent Scenario Tests` be split into smaller, more focused modules?**
  _Cohesion score 0.13446969696969696 - nodes in this community are weakly interconnected._
- **Should `LiveKit Integration Testing` be split into smaller, more focused modules?**
  _Cohesion score 0.06451612903225806 - nodes in this community are weakly interconnected._