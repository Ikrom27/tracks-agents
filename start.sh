#!/usr/bin/env bash
# Единый скрипт запуска MAS Logistics (tracks-agents)
#
# Использование:
#   ./start.sh           — полный запуск (Docker + симуляция + GUI)
#   ./start.sh --no-gui  — без GUI (для проверки в терминале)
#   ./start.sh --verify  — поднять инфраструктуру, прогнать 20 тактов, проверить Redis и выйти
#
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

NO_GUI=0
VERIFY=0
for arg in "$@"; do
  case "$arg" in
    --no-gui) NO_GUI=1 ;;
    --verify) VERIFY=1; NO_GUI=1 ;;
    -h|--help)
      echo "Использование: ./start.sh [--no-gui] [--verify]"
      exit 0
      ;;
  esac
done

log()  { printf '\033[1;34m▶\033[0m %s\n' "$*"; }
ok()   { printf '\033[1;32m✓\033[0m %s\n' "$*"; }
fail() { printf '\033[1;31m✗\033[0m %s\n' "$*"; exit 1; }

PIDS=()

cleanup() {
  log "Остановка процессов..."
  for pid in "${PIDS[@]:-}"; do
    kill "$pid" 2>/dev/null || true
  done
  pkill -f "${ROOT}/src/services" 2>/dev/null || true
  pkill -f "${ROOT}/src/agents/run_agent" 2>/dev/null || true
  pkill -f "${ROOT}/src/gui/app" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

free_port() {
  local port=$1
  if lsof -ti ":$port" >/dev/null 2>&1; then
    lsof -ti ":$port" | xargs kill -9 2>/dev/null || true
    sleep 0.5
  fi
}

stop_previous() {
  log "Остановка предыдущих процессов..."
  pkill -f "${ROOT}/src/services" 2>/dev/null || true
  pkill -f "${ROOT}/src/agents/run_agent" 2>/dev/null || true
  pkill -f "${ROOT}/src/gui/app" 2>/dev/null || true
  pkill -f "run_agent.py.*Truck_" 2>/dev/null || true
  pkill -f "simulator.py" 2>/dev/null || true
  sleep 1
  free_port 8001
  free_port 8090
}

purge_rabbitmq_queues() {
  if ! curl -sf -u mas:mas_secret http://localhost:15672/api/overview >/dev/null 2>&1; then
    return
  fi
  log "Очистка старых очередей RabbitMQ..."
  "$PY" - <<'PYEOF' 2>/dev/null || true
import json, urllib.request, base64
auth = base64.b64encode(b"mas:mas_secret").decode()
req = urllib.request.Request("http://localhost:15672/api/queues")
req.add_header("Authorization", f"Basic {auth}")
with urllib.request.urlopen(req, timeout=5) as r:
    for q in json.loads(r.read()):
        name = q["name"]
        del_req = urllib.request.Request(
            f"http://localhost:15672/api/queues/%2F/{name}",
            method="DELETE",
        )
        del_req.add_header("Authorization", f"Basic {auth}")
        try:
            urllib.request.urlopen(del_req, timeout=3)
        except Exception:
            pass
PYEOF
  ok "Очереди RabbitMQ очищены"
}

# --- 0. Остановить прошлый запуск ---
stop_previous

# --- 1. Python venv ---
log "Проверка виртуального окружения..."
if [[ ! -d .venv ]]; then
  python3 -m venv .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate
pip install -r requirements.txt -q
PY="${ROOT}/.venv/bin/python"
export PYTHONPATH="${ROOT}/src"

# --- 2. Colima + Docker ---
export DOCKER_HOST="${DOCKER_HOST:-unix://${HOME}/.colima/default/docker.sock}"

ensure_docker() {
  if docker ps >/dev/null 2>&1; then
    return 0
  fi
  log "Colima не отвечает — перезапуск..."
  colima stop 2>/dev/null || true
  sleep 2
  colima start --cpu 2 --memory 4 || return 1
  export DOCKER_HOST="unix://${HOME}/.colima/default/docker.sock"
  for ((i=1; i<=30; i++)); do
    if docker ps >/dev/null 2>&1; then
      return 0
    fi
    sleep 1
  done
  return 1
}

log "Запуск Colima / Docker..."
ensure_docker || fail "Docker недоступен. Попробуйте: colima stop && colima start"
ok "Colima / Docker работает"

log "Запуск Docker-сервисов (RabbitMQ, Redis, PostgreSQL)..."
docker-compose -f docker/docker-compose.yml up -d

wait_port() {
  local host=$1 port=$2 name=$3 tries=${4:-30}
  for ((i=1; i<=tries; i++)); do
    if nc -z "$host" "$port" 2>/dev/null; then
      ok "$name доступен (:$port)"
      return 0
    fi
    sleep 1
  done
  fail "$name не ответил на порту $port за ${tries}s"
}

wait_port localhost 5672 "RabbitMQ"
wait_port localhost 6379 "Redis"
wait_port localhost 5432 "PostgreSQL"

log "Ожидание готовности RabbitMQ..."
for ((i=1; i<=40; i++)); do
  if curl -sf -u mas:mas_secret http://localhost:15672/api/overview >/dev/null 2>&1; then
    ok "RabbitMQ Management API готов"
    break
  fi
  sleep 1
  if [[ $i -eq 40 ]]; then
    fail "RabbitMQ Management API не ответил"
  fi
done
sleep 2
purge_rabbitmq_queues

# --- 3. Локальные Python-сервисы ---
start_bg() {
  local name=$1
  shift
  log "$name..."
  "$@" &
  PIDS+=($!)
}

start_bg "Map Service"          "$PY" src/services/map_service.py
start_bg "State Writer"         "$PY" src/services/state_writer.py
start_bg "Cargo Dispatcher"     "$PY" src/services/cargo_dispatcher.py
start_bg "Analytics"            "$PY" src/services/analytics.py

sleep 1

for id in Truck_1 Truck_2 Truck_3 Truck_4 Truck_5; do
  start_bg "Agent $id" "$PY" src/agents/run_agent.py --agent-id "$id"
done

sleep 2
start_bg "Simulator"            "$PY" src/services/simulator.py

# --- 4. Режим --verify ---
if [[ "$VERIFY" -eq 1 ]]; then
  log "Проверка: ожидание 20 тактов (~8 сек)..."
  sleep 8

  AGENTS=$("$PY" - <<'PYEOF'
import json
import redis

r = redis.Redis(host="localhost", port=6379, decode_responses=True)
data = r.hgetall("mas:agents:state")
meta = r.get("mas:sim:meta")
print(len(data))
if meta:
    print(json.loads(meta).get("tick", 0))
for v in data.values():
    s = json.loads(v)
    print(s["agent_id"], s["state"], s.get("position"))
PYEOF
)

  COUNT=$(echo "$AGENTS" | head -1)
  TICK=$(echo "$AGENTS" | sed -n '2p')

  if [[ "${COUNT:-0}" -ge 3 ]]; then
    ok "В Redis ${COUNT} агентов, такт ${TICK:-?}"
    echo "$AGENTS" | tail -n +3
    ok "Проверка пройдена"
    exit 0
  else
    fail "В Redis только ${COUNT:-0} агентов — что-то не так"
  fi
fi

# --- 5. GUI или ожидание ---
if [[ "$NO_GUI" -eq 1 ]]; then
  log "Симуляция запущена (без GUI). Ctrl+C для остановки."
  log "RabbitMQ UI: http://localhost:15672  (mas / mas_secret)"
  log "Map API:     http://127.0.0.1:8001/graph"
  log "Dashboard:   http://127.0.0.1:8090/"
  wait
else
  sleep 1
  log "Web Dashboard (браузер)..."
  log "Откроется: http://127.0.0.1:8090/"
  exec "$PY" src/gui/app.py
fi
