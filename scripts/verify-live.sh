#!/usr/bin/env bash
set -euo pipefail

BASE=${BASE:-http://127.0.0.1:8000}
python3 - "$BASE" <<'PY'
import json
import sys
import urllib.request

base = sys.argv[1].rstrip("/")
with urllib.request.urlopen(base + "/api/status", timeout=10) as response:
    status = json.load(response)
for name in ("kv", "moe", "sopro", "omnivoice"):
    item = status.get(name, {})
    print(f"{name:10} {item.get('mode', '?'):10} {item.get('detail', '')}")
with urllib.request.urlopen(base + "/api/moe/data", timeout=10) as response:
    data = json.load(response)
run = data.get("recording")
print("moe recording:", run.get("id") if run else None)
if run:
    rows = run.get("results", {}).get("assistant-brief", {}).get("placements", [])
    for row in rows:
        print(" ", row.get("label"), row.get("status"), row.get("ttft_ms"), row.get("decode_tps"))
PY
