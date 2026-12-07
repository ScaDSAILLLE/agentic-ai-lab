#!/usr/bin/env bash
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$ROOT"

LAB_HOST=${LAB_HOST:-0.0.0.0}
LAB_PORT=${LAB_PORT:-8000}
SOPRO_PY=${SOPRO_PY:-$ROOT/.venv-sopro/bin/python}
OMNI_PY=${OMNI_PY:-$ROOT/.venv-omni/bin/python}
PYTHON=${PYTHON:-python3}

mkdir -p logs runs

running() {
    [[ -f "$1" ]] && kill -0 "$(cat "$1")" 2>/dev/null
}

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
if [[ -z "${LAB_MOE_URL:-}" ]]; then
    echo "Hinweis: LAB_MOE_URL ist nicht gesetzt; die Strata-Station bleibt auf Aufzeichnung/Vorschau." >&2
fi

if [[ -f logs/kv.pid ]] && running logs/kv.pid; then
    echo "Hinweis: TriAttention-Runner läuft noch. Vor einem KV-Live-Lauf OmniVoice wieder pausieren." >&2
fi

if ! running logs/sopro.pid && [[ -x "$SOPRO_PY" ]]; then
    setsid nohup "$SOPRO_PY" apps/tts/worker.py sopro --port 8091 --threads 4 \
        --voice voice/reference.wav \
        > logs/sopro.log 2>&1 < /dev/null &
    echo $! > logs/sopro.pid
    echo "Sopro gestartet (CPU, Port 8091)"
fi

if [[ "${LAB_OMNI_DISABLED:-0}" != "1" ]] && ! running logs/omnivoice.pid && [[ -x "$OMNI_PY" ]]; then
    setsid env USE_HUB_KERNELS=NO CUDA_DEVICE_ORDER=PCI_BUS_ID CUDA_VISIBLE_DEVICES="${OMNI_GPU:-0}" \
        nohup "$OMNI_PY" apps/tts/worker.py omnivoice --port 8092 \
        --voice voice/reference.wav --transcript voice/reference.txt \
        > logs/omnivoice.log 2>&1 < /dev/null &
    echo $! > logs/omnivoice.pid
    echo "OmniVoice gestartet (CUDA-Gerät ${OMNI_GPU:-0}, Port 8092)"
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
    echo "Gateway gestartet auf http://$LAB_HOST:$LAB_PORT/"
fi

echo
echo "Status:"
for _ in $(seq 1 20); do
    if curl -fsS --max-time 2 "http://127.0.0.1:$LAB_PORT/api/status" >/tmp/start-lab-status.json 2>/dev/null; then
        python3 -m json.tool /tmp/start-lab-status.json || cat /tmp/start-lab-status.json
        break
    fi
    sleep 0.5
done
echo
echo "Lokal:  http://127.0.0.1:$LAB_PORT/"
echo "LAN:    http://$(hostname -I | awk '{print $1}'):$LAB_PORT/ (aus WSL)"
echo "Strata: scripts/start-strata-wsl.sh · TriAttention: scripts/start-triattention-wsl.sh"
