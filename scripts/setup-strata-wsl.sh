#!/usr/bin/env bash
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$ROOT"
export PATH="$HOME/.local/bin:$PATH"
VERSION=0.2.28
FEED="https://github.com/Niko1221/Strata/releases/download/v${VERSION}"

if command -v strata >/dev/null 2>&1; then
    echo "Strata ist bereits installiert: $(strata --version)"
else
    work=$(mktemp -d)
    trap 'rm -rf "$work"' EXIT
    curl -fsSL --connect-timeout 15 --max-time 120 -o "$work/install.sh" "$FEED/install.sh"
    curl -fsSL --connect-timeout 15 --max-time 120 -o "$work/SHA256SUMS.txt" "$FEED/SHA256SUMS.txt"
    expected=$(awk '$2 == "install.sh" {print $1}' "$work/SHA256SUMS.txt")
    actual=$(sha256sum "$work/install.sh" | awk '{print $1}')
    if [[ -z "$expected" || "$expected" != "$actual" ]]; then
        echo "Installers checksum mismatch; aborting." >&2
        exit 1
    fi
    sh "$work/install.sh"
fi

mkdir -p "$HOME/models/strata"
echo
echo "Nächster Schritt – Plan prüfen, noch nichts herunterladen:"
echo "  scripts/start-strata-wsl.sh --plan"
echo "Dann starten:"
echo "  scripts/start-strata-wsl.sh"
