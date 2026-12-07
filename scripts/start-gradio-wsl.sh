#!/usr/bin/env bash
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
export PATH="$HOME/.local/bin:$PATH"
cd "$ROOT/gradio_app"

LAB_GATEWAY_URL=${LAB_GATEWAY_URL:-http://127.0.0.1:8000}
export LAB_GATEWAY_URL

if ! command -v uv >/dev/null 2>&1; then
    echo "uv fehlt. Installation: https://docs.astral.sh/uv/" >&2
    exit 1
fi

if ! curl -fsS --max-time 3 "$LAB_GATEWAY_URL/api/status" >/dev/null 2>&1; then
    echo "Hinweis: Gateway unter $LAB_GATEWAY_URL nicht erreichbar." >&2
    echo "Starte zuerst ./scripts/start-lab-wsl.sh; die Gradio-App startet ihn nicht." >&2
fi

exec uv run app.py "$@"
