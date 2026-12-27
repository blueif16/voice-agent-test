#!/usr/bin/env bash
# Punto de entrada unificado para la demo del agente de voz Apex.
#   - Libera el puerto del portal (por defecto 47821) de cualquier proceso viejo
#   - Crea el venv de Python en agent/.venv en la primera ejecución
#   - Instala dependencias de Python + npm si faltan
#   - Lanza el portal Node Y el worker del agente LiveKit de Python en paralelo
#   - Ctrl-C detiene ambos limpiamente

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

# Carga .env para que PORT (y el resto) sean visibles para este script.
if [ -f .env ]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi

PORT="${PORT:-47821}"
VENV_DIR="$ROOT/agent/.venv"
PY_BIN="${PYTHON:-python3}"

# ----- verificación previa: liberar el puerto del portal + matar workers viejos ---------

if command -v lsof >/dev/null 2>&1; then
  PIDS="$(lsof -ti tcp:"$PORT" 2>/dev/null || true)"
  if [ -n "$PIDS" ]; then
    echo "[startup] liberando el puerto $PORT (terminando PIDs: $PIDS)"
    # shellcheck disable=SC2086
    kill -9 $PIDS 2>/dev/null || true
  fi
fi

# El worker del agente LiveKit no enlaza un puerto local, así que la liberación
# de puerto anterior no lo ve. Mata cualquier worker `python -m agent.main` viejo
# de ejecuciones previas para que no compita con el nuevo por el despacho de trabajos de LiveKit.
# Se compara con `-m agent.main` y no con la ruta del binario de python, porque en macOS
# Python se invoca vía .../Python.app/Contents/MacOS/Python (P mayúscula).
if command -v pgrep >/dev/null 2>&1; then
  STALE_AGENTS="$(pgrep -f -- '-m agent.main' 2>/dev/null || true)"
  if [ -n "$STALE_AGENTS" ]; then
    echo "[startup] terminando workers del agente viejos (PIDs: $STALE_AGENTS)"
    # shellcheck disable=SC2086
    kill -9 $STALE_AGENTS 2>/dev/null || true
  fi
fi

# El modo dev de LiveKit usa multiprocessing.spawn de Python para los subprocesos worker.
# Cuando el padre muere (Ctrl-C, caída o recarga en caliente), los hijos spawn sobreviven
# y son reasignados a init (ppid=1). Cada hijo superviviente sigue registrado
# en LiveKit Cloud y compite con el worker nuevo por el despacho de trabajos, así que el
# usuario oye la misma frase repetida por distintos procesos ("voces
# distintas"). Mata esos huérfanos antes de lanzar.
ORPHANS="$(ps -eo pid,ppid,command 2>/dev/null | awk '/multiprocessing\.(spawn|resource_tracker)/ && $2==1 {print $1}')"
if [ -n "$ORPHANS" ]; then
  echo "[startup] terminando workers multiprocessing huérfanos (PIDs: $ORPHANS)"
  # shellcheck disable=SC2086
  kill -9 $ORPHANS 2>/dev/null || true
fi

# ----- venv de python + dependencias --------------------------------------------------

if [ ! -d "$VENV_DIR" ]; then
  echo "[startup] creando venv de python en $VENV_DIR"
  "$PY_BIN" -m venv "$VENV_DIR"
fi

# shellcheck disable=SC1091
source "$VENV_DIR/bin/activate"

if ! python -c "import livekit.agents, langgraph, langchain_google_genai" >/dev/null 2>&1; then
  echo "[startup] instalando dependencias de python (la primera ejecución puede tardar unos minutos)"
  pip install --upgrade pip >/dev/null
  pip install -r agent/requirements.txt
fi

# ----- dependencias de node -----------------------------------------------------------

if [ ! -d node_modules ]; then
  echo "[startup] instalando dependencias de npm"
  npm install
fi

# ----- verificación de credenciales --------------------------------------------

missing=()
for var in LIVEKIT_URL LIVEKIT_API_KEY LIVEKIT_API_SECRET GOOGLE_API_KEY DEEPGRAM_API_KEY; do
  if [ -z "${!var:-}" ]; then
    missing+=("$var")
  fi
done
if [ ${#missing[@]} -gt 0 ]; then
  echo "[startup] ADVERTENCIA: faltan variables de entorno en .env: ${missing[*]}"
fi

# ----- lanzar ambos procesos ----------------------------------------------

LOG_DIR="$ROOT/.logs"
mkdir -p "$LOG_DIR"

cleanup() {
  echo ""
  echo "[startup] apagando..."
  if [ -n "${NODE_PID:-}" ]; then kill "$NODE_PID" 2>/dev/null || true; fi
  if [ -n "${AGENT_PID:-}" ]; then kill "$AGENT_PID" 2>/dev/null || true; fi
  wait 2>/dev/null || true
  echo "[startup] listo."
  exit 0
}
trap cleanup INT TERM

echo "[startup] lanzando portal Node en :$PORT  -> $LOG_DIR/portal.log"
PORT="$PORT" npm run dev >"$LOG_DIR/portal.log" 2>&1 &
NODE_PID=$!

echo "[startup] lanzando worker del agente LiveKit de Python  -> $LOG_DIR/agent.log"
python -m agent.main dev >"$LOG_DIR/agent.log" 2>&1 &
AGENT_PID=$!

echo ""
echo "[startup] portal:  http://localhost:$PORT      (PID $NODE_PID)"
echo "[startup] agent:   el worker de livekit está activo     (PID $AGENT_PID)"
echo "[startup] logs:    tail -f $LOG_DIR/portal.log $LOG_DIR/agent.log"
echo "[startup] presiona Ctrl-C para detener."

wait
