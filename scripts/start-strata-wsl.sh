#!/usr/bin/env bash
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$ROOT"
export PATH="$HOME/.local/bin:$PATH"

if ! command -v strata >/dev/null 2>&1; then
    echo "strata fehlt. Zuerst scripts/setup-strata-wsl.sh ausführen." >&2
    exit 1
fi

ARGS=(
    --family qwen4-35b-a3b
    --model UD-Q4_K_XL
    --context 8192
    --parallel 1
    --vision off
    --mtp off
    --drafting off
    --loop off
    --ple q4
    --thinking off
    --effort off
    --gpu 1
    --access local
    --port 8082
    --data-dir "$HOME/models/strata"
    --tune skip
)

case "${1:-}" in
    --stop)
        strata launch --stop
        ;;
    --status)
        strata launch --status
        ;;
    --plan)
        strata launch "${ARGS[@]}" --plan
        ;;
    *)
        strata launch "${ARGS[@]}" --save-preset workshop --yes --no-tui
        ;;
esac
