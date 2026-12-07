#!/usr/bin/env bash
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$ROOT"
export PATH="$HOME/.local/bin:$PATH"

if command -v strata >/dev/null 2>&1; then
    strata launch --stop 2>/dev/null || true
if [[ -f /tmp/llama-moe-reference.pid ]]; then
    kill "$(cat /tmp/llama-moe-reference.pid)" 2>/dev/null || true
    rm -f /tmp/llama-moe-reference.pid
fi
fi

for name in gateway omnivoice sopro moe kv; do
    pidfile="logs/$name.pid"
    [[ -f "$pidfile" ]] || continue
    pid=$(cat "$pidfile")
    if kill -0 "$pid" 2>/dev/null; then
        kill "$pid" 2>/dev/null || true
        for _ in $(seq 1 20); do
            kill -0 "$pid" 2>/dev/null || break
            sleep 0.25
        done
        kill -9 "$pid" 2>/dev/null || true
        echo "$name gestoppt"
    fi
    rm -f "$pidfile"
done
