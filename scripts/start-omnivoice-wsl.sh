#!/usr/bin/env bash
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$ROOT"
PY=${OMNI_PY:-$ROOT/.venv-omni/bin/python}
GPU=${OMNI_GPU:-0}
PID=logs/omnivoice.pid
LOG=logs/omnivoice.log
URL=http://127.0.0.1:8092/health
wait_seconds=${OMNI_START_TIMEOUT:-120}

ready() {
    curl -fsS --max-time 2 "$URL" | python3 -c \
        'import json, sys; data = json.load(sys.stdin); sys.exit(not (data.get("status") == "ok" and data.get("engine") == "omnivoice"))' \
        2>/dev/null
}

running() {
    local pid
    [[ -s "$1" ]] || return 1
    pid=$(<"$1")
    [[ "$pid" =~ ^[1-9][0-9]*$ ]] && kill -0 "$pid" 2>/dev/null &&
        [[ $(ps -p "$pid" -o stat=) != Z* ]]
}

if ready 2>/dev/null; then
    echo "OmniVoice ist bereit ($URL)."
    exit 0
fi

if ! running "$PID"; then
    if [[ "$GPU" == "${LAB_KV_GPU:-0}" ]] && (
        running logs/kv.pid || curl -fsS --max-time 2 "${LAB_KV_RUNNER_URL:-http://127.0.0.1:8093}/health" >/dev/null 2>&1
    ); then
        echo "TriAttention läuft auf der für OmniVoice vorgesehenen GPU. Erst bash scripts/stop-triattention-wsl.sh ausführen." >&2
        exit 1
    fi
    if [[ ! -x "$PY" ]]; then
        echo "OmniVoice-Python fehlt: $PY. Siehe docs/gradio-app.md oder setze OMNI_PY." >&2
        exit 1
    fi
    if [[ ! -s voice/reference.wav || ! -s voice/reference.txt ]]; then
        echo "OmniVoice braucht voice/reference.wav und voice/reference.txt auf dem Host." >&2
        exit 1
    fi
    mkdir -p logs
    setsid env USE_HUB_KERNELS=NO CUDA_DEVICE_ORDER=PCI_BUS_ID CUDA_VISIBLE_DEVICES="$GPU" \
        nohup "$PY" apps/tts/worker.py omnivoice --host 127.0.0.1 --port 8092 \
        --voice voice/reference.wav --transcript voice/reference.txt >"$LOG" 2>&1 </dev/null &
    echo $! > "$PID"
    echo "OmniVoice lädt auf CUDA-Gerät $GPU. Log: $LOG"
fi

[[ "${1:-}" == "--background" ]] && exit 0
deadline=$((SECONDS + wait_seconds))
while ((SECONDS < deadline)); do
    if ready 2>/dev/null; then
        echo "OmniVoice ist bereit ($URL)."
        exit 0
    fi
    if ! running "$PID"; then
        echo "OmniVoice wurde vor der Bereitschaft beendet. Siehe $LOG." >&2
        exit 1
    fi
    sleep 1
done
echo "OmniVoice ist noch nicht bereit. Beim ersten Start kann der Download länger dauern; siehe $LOG." >&2
exit 1
