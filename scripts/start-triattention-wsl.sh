#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$ROOT"
mkdir -p logs/triattention
PYTHON=${PYTHON:-python3}
GPU=${LAB_KV_GPU:-0}
RUNNER=${LAB_KV_RUNNER_URL:-http://127.0.0.1:8093}

if [[ "${LAB_PAUSE_OMNI:-1}" == "1" && -f logs/omnivoice.pid ]]; then
    pid=$(cat logs/omnivoice.pid)
    if kill -0 "$pid" 2>/dev/null; then
        kill "$pid" 2>/dev/null || true
        for _ in $(seq 1 30); do kill -0 "$pid" 2>/dev/null || break; sleep .5; done
        echo "OmniVoice pausiert (GPU ${GPU} für TriAttention)."
    fi
fi

if [[ -f logs/kv.pid ]] && kill -0 "$(cat logs/kv.pid)" 2>/dev/null; then
    echo "TriAttention-Runner läuft bereits (PID $(cat logs/kv.pid))."
else
    setsid env LAB_KV_GPU="$GPU" \
        nohup "$PYTHON" scripts/kv_runner.py --host 127.0.0.1 --port 8093 \
        > logs/triattention/runner.log 2>&1 < /dev/null &
    echo $! > logs/kv.pid
    echo "TriAttention-Runner gestartet (PID $(cat logs/kv.pid), GPU ${GPU})."
fi

for _ in $(seq 1 40); do
    if curl -fsS --max-time 2 "$RUNNER/health" >/tmp/triattention-health.json 2>/dev/null; then
        python3 -m json.tool /tmp/triattention-health.json
        exit 0
    fi
    sleep .5
done
echo "TriAttention-Runner antwortet nicht." >&2
exit 1
