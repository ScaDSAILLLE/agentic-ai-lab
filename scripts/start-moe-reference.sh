#!/usr/bin/env bash
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$ROOT"
LLAMA=${LLAMA_REFERENCE:-/home/livinglab/tools/llama.cpp-b13032/llama-b13032/llama-server}
MODEL=${QWEN4_GGUF:-$HOME/models/qwen4-gguf/UD-Q4_K_XL/Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf}
LIBS=${LLAMA_LIBS:-/home/livinglab/tools/syslibs/usr/lib/x86_64-linux-gnu:/home/livinglab/tools/llama.cpp-b13032/llama-b13032:/home/livinglab/tools/llama.cpp-b13032/cudart-llama-b13032-bin-ubuntu-cuda-12.8-x64}

case "${1:-}" in
    --stop)
        if [[ -f /tmp/llama-moe-reference.pid ]]; then
            kill "$(cat /tmp/llama-moe-reference.pid)" 2>/dev/null || true
            rm -f /tmp/llama-moe-reference.pid
        fi
        exit 0
        ;;
esac

[[ -x "$LLAMA" ]] || { echo "llama-server fehlt: $LLAMA" >&2; exit 1; }
[[ -f "$MODEL" ]] || { echo "Qwen4-GGUF fehlt: $MODEL" >&2; exit 1; }
mkdir -p logs
setsid env LD_LIBRARY_PATH="$LIBS" CUDA_DEVICE_ORDER=PCI_BUS_ID CUDA_VISIBLE_DEVICES=0 \
    nohup "$LLAMA" -m "$MODEL" --host 127.0.0.1 --port 8083 \
    -ngl all -np 1 -t 6 -tb 6 --cache-reuse 0 --cache-ram 0 -c 8192 \
    > logs/moe-reference.log 2>&1 < /dev/null &
echo $! > /tmp/llama-moe-reference.pid
for _ in $(seq 1 60); do
    if curl -fsS --max-time 2 http://127.0.0.1:8083/health >/dev/null 2>&1; then
        echo "GPU-only-Referenz auf http://127.0.0.1:8083"
        exit 0
    fi
    sleep 1
done
echo "Referenz-Engine wurde nicht rechtzeitig bereit." >&2
tail -30 logs/moe-reference.log >&2
exit 1
