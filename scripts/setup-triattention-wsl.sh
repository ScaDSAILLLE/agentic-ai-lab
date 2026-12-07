#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$ROOT"
TRIATTN_DIR=${TRIATTN_DIR:-/home/livinglab/tools/triattention}
TRIATTN_COMMIT=${TRIATTN_COMMIT:-ee5e2f853489fa8139ec3ad75e4f1ef2e11e6ce8}
VENV=${LAB_TRIATTN_VENV:-/home/livinglab/venvs/tri}
MODEL=${LAB_KV_MODEL:-/home/livinglab/models/qwen3-8b}
MODEL_REV=${LAB_QWEN3_REV:-b968826d9c46dd6066d109eabc6255188de91218}
STATS=${LAB_KV_STATS:-$TRIATTN_DIR/triattention/calibration/for_aime25_experiment/qwen3_8b.pt}

command -v uv >/dev/null || { echo "uv fehlt." >&2; exit 1; }

if [[ ! -d "$TRIATTN_DIR/.git" ]]; then
    mkdir -p "$(dirname "$TRIATTN_DIR")"
    git clone https://github.com/WeianMao/triattention.git "$TRIATTN_DIR"
fi
git -C "$TRIATTN_DIR" fetch --all --tags
git -C "$TRIATTN_DIR" checkout "$TRIATTN_COMMIT"
if git -C "$TRIATTN_DIR" apply --check "$ROOT/scripts/patches/triattention-vllm018-state.patch" 2>/dev/null; then
    git -C "$TRIATTN_DIR" apply "$ROOT/scripts/patches/triattention-vllm018-state.patch"
    echo "TriAttention state.py Patch angewendet."
elif ! grep -q 'reason != "batch_queue_dedup"' "$TRIATTN_DIR/triattention/vllm/runtime/state.py"; then
    echo "TriAttention Patch passt nicht; Abbruch." >&2
    exit 1
fi

if [[ ! -x "$VENV/bin/python" ]]; then
    uv venv --python 3.11 "$VENV"
fi
uv pip install --python "$VENV/bin/python" 'vllm==0.18.0'
uv pip install --python "$VENV/bin/python" -e "$TRIATTN_DIR"

if [[ ! -f "$MODEL/config.json" ]]; then
    mkdir -p "$MODEL"
    "$VENV/bin/hf" download Qwen/Qwen3-8B --revision "$MODEL_REV" --local-dir "$MODEL"
fi
test -f "$STATS" || { echo "Kalibrierung fehlt: $STATS" >&2; exit 1; }

if ! command -v gcc >/dev/null 2>&1; then
    if [[ ! -x /home/livinglab/tools/zig/zig ]]; then
        mkdir -p /home/livinglab/tools/zig
        curl -fL https://ziglang.org/download/0.15.2/zig-x86_64-linux-0.15.2.tar.xz -o /tmp/zig.tar.xz
        tar -xJf /tmp/zig.tar.xz -C /home/livinglab/tools/zig --strip-components=1
    fi
    cat > /home/livinglab/tools/zig-cc <<'CC'
#!/bin/sh
set -eu
args=""
for arg in "$@"; do
  if [ "$arg" = "-l:libcuda.so.1" ]; then
    args="$args /usr/lib/wsl/lib/libcuda.so.1"
  else
    args="$args \"$arg\""
  fi
done
eval "exec /home/livinglab/tools/zig/zig cc $args"
CC
    chmod +x /home/livinglab/tools/zig-cc
fi

if [[ -e "$ROOT/.venv-tri" && ! -L "$ROOT/.venv-tri" ]]; then
    echo "Hinweis: $ROOT/.venv-tri ist kein Symlink; nutze $VENV direkt."
else
    ln -sfn "$VENV" "$ROOT/.venv-tri"
fi

"$VENV/bin/python" - <<'PY'
import torch, vllm
print("vLLM", vllm.__version__, "torch", torch.__version__, "cuda", torch.cuda.is_available())
PY
echo "TriAttention-Stack bereit."
echo "Weiter: ./scripts/start-triattention-wsl.sh"
