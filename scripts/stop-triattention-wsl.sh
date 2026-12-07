#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$ROOT"
if [[ -f logs/kv.pid ]]; then
    pid=$(cat logs/kv.pid)
    if kill -0 "$pid" 2>/dev/null; then
        kill "$pid" 2>/dev/null || true
        for _ in $(seq 1 40); do kill -0 "$pid" 2>/dev/null || break; sleep .5; done
        kill -9 "$pid" 2>/dev/null || true
    fi
    rm -f logs/kv.pid
    echo "TriAttention-Runner gestoppt."
else
    echo "Kein TriAttention-Runner gestartet."
fi
