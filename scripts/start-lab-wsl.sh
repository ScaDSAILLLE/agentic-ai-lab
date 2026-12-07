#!/usr/bin/env bash
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$ROOT"

LAB_HOST=${LAB_HOST:-0.0.0.0}
LAB_PORT=${LAB_PORT:-8000}
SOPRO_PY=${SOPRO_PY:-$ROOT/.venv-sopro/bin/python}
PYTHON=${PYTHON:-python3}

mkdir -p logs runs

running() {
    local pid
    [[ -s "$1" ]] || return 1
    pid=$(<"$1")
    [[ "$pid" =~ ^[1-9][0-9]*$ ]] && kill -0 "$pid" 2>/dev/null &&
        [[ $(ps -p "$pid" -o stat=) != Z* ]]
}

case "${1:-}" in
    "") ;;
    --restart-gateway)
        if running logs/gateway.pid; then
            gateway_pid=$(<logs/gateway.pid)
            if [[ ! $(ps -p "$gateway_pid" -o args=) =~ [[:space:]]server\.py[[:space:]] ]]; then
                echo "Die Gateway-PID gehört nicht zu server.py. PID-Datei und Port prüfen." >&2
                exit 1
            fi
            kill "$gateway_pid"
            for _ in $(seq 1 20); do
                running logs/gateway.pid || break
                sleep .25
            done
            if running logs/gateway.pid; then
                echo "Der alte Gateway-Prozess wurde noch nicht beendet." >&2
                exit 1
            fi
        fi
        rm -f logs/gateway.pid
        ;;
    *) echo "Aufruf: bash scripts/start-lab-wsl.sh [--restart-gateway]" >&2; exit 2 ;;
esac

LAB_KV_RUNNER_URL=${LAB_KV_RUNNER_URL:-http://127.0.0.1:8093}
LAB_KV_EXPECTED=${LAB_KV_EXPECTED:-qwen3}
LAB_KV_ENGINE=${LAB_KV_ENGINE:-TriAttention · vLLM 0.18.0}
LAB_KV_COMMIT=${LAB_KV_COMMIT:-ee5e2f853489fa8139ec3ad75e4f1ef2e11e6ce8}
LAB_KV_HARDWARE=${LAB_KV_HARDWARE:-RTX 3090 24 GB · WSL2}
LAB_KV_SOFTWARE=${LAB_KV_SOFTWARE:-vLLM 0.18.0 · PyTorch 2.10 · CUDA 12.8}
if ! curl -fsS --max-time 2 "$LAB_KV_RUNNER_URL/health" >/dev/null 2>&1; then
    echo "Hinweis: TriAttention-Runner unter $LAB_KV_RUNNER_URL nicht erreichbar; KV bleibt auf Aufzeichnung/Vorschau." >&2
fi
LAB_MOE_URL=${LAB_MOE_URL:-http://127.0.0.1:8082}
LAB_MOE_EXPECTED=${LAB_MOE_EXPECTED:-qwen4}
LAB_MOE_PLACEMENT=${LAB_MOE_PLACEMENT:-Strata UD-Q4_K_XL · RTX 3090 · 8192 Kontext}
LAB_MOE_ENGINE=${LAB_MOE_ENGINE:-strata-q4-lite 0.1.75.1 · GGUF}
LAB_MOE_HARDWARE=${LAB_MOE_HARDWARE:-RTX 3090 24 GB · WSL2 · CUDA 13}
LAB_MOE_CONTEXT=${LAB_MOE_CONTEXT:-8192}

if [[ "${1:-}" != "--restart-gateway" ]] && ! running logs/sopro.pid && [[ -x "$SOPRO_PY" ]]; then
    setsid nohup "$SOPRO_PY" apps/tts/worker.py sopro --port 8091 --threads 4 \
        --voice voice/reference.wav > logs/sopro.log 2>&1 < /dev/null &
    echo $! > logs/sopro.pid
    echo "Sopro gestartet (CPU, Port 8091)"
fi

if [[ "${1:-}" != "--restart-gateway" && "${LAB_OMNI_DISABLED:-0}" != "1" ]]; then
    if ! LAB_KV_RUNNER_URL="$LAB_KV_RUNNER_URL" bash "$ROOT/scripts/start-omnivoice-wsl.sh" --background; then
        echo "Hinweis: OmniVoice bleibt aus. Gateway und andere Stationen starten weiter." >&2
    fi
fi

if ! running logs/gateway.pid; then
    setsid env LAB_MOE_URL="$LAB_MOE_URL" LAB_MOE_EXPECTED="$LAB_MOE_EXPECTED" \
        LAB_MOE_PLACEMENT="$LAB_MOE_PLACEMENT" LAB_MOE_ENGINE="$LAB_MOE_ENGINE" \
        LAB_MOE_HARDWARE="$LAB_MOE_HARDWARE" LAB_MOE_CONTEXT="$LAB_MOE_CONTEXT" \
        LAB_KV_RUNNER_URL="$LAB_KV_RUNNER_URL" LAB_KV_EXPECTED="$LAB_KV_EXPECTED" \
        LAB_KV_ENGINE="$LAB_KV_ENGINE" LAB_KV_COMMIT="$LAB_KV_COMMIT" \
        LAB_KV_HARDWARE="$LAB_KV_HARDWARE" LAB_KV_SOFTWARE="$LAB_KV_SOFTWARE" \
        nohup "$PYTHON" server.py --host "$LAB_HOST" --port "$LAB_PORT" \
        > logs/gateway.log 2>&1 < /dev/null &
    echo $! > logs/gateway.pid
    echo "Gateway startet auf http://$LAB_HOST:$LAB_PORT/"
fi

for _ in $(seq 1 20); do
    if status=$(curl -fsS --max-time 6 "http://127.0.0.1:$LAB_PORT/api/status" 2>/dev/null) && running logs/gateway.pid; then
        python3 -m json.tool <<< "$status"
        echo "Gateway bereit: http://127.0.0.1:$LAB_PORT/"
        exit 0
    fi
    running logs/gateway.pid || break
    sleep .5
done
echo "Gateway nicht bereit. Port prüfen; siehe logs/gateway.log." >&2
exit 1
