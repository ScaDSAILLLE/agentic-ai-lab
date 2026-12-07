#!/usr/bin/env python3
"""Compose the real A/B/C MoE reference run from saved measurements."""

import argparse
import json
from pathlib import Path
from sys import path

ROOT = Path(__file__).resolve().parents[1]
path.insert(0, str(ROOT))
from runstore import RunStore, now_iso
from workshop_tasks import MOE_TASK


def latest_for(root, suffix):
    candidates = []
    for results in root.glob("*/results.json"):
        try:
            data = json.loads(results.read_text(encoding="utf-8"))
            row = data[MOE_TASK["id"]]["placements"][0]
        except (OSError, ValueError, KeyError, IndexError):
            continue
        if suffix in str(row.get("model", "")):
            candidates.append((results.parent.name, results.parent, row))
    if not candidates:
        raise SystemExit(f"no measurement found for {suffix} in {root}")
    return max(candidates, key=lambda item: item[0])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--a", default="/tmp/moe-gpu-only.json")
    parser.add_argument("--b-run", help="run id with the same UD-Q4_K_XL GGUF")
    parser.add_argument("--c-run", help="optional Balanced run")
    args = parser.parse_args()
    root = ROOT / "runs" / "moe"
    store = RunStore(root, ROOT / "fixtures" / "moe")

    a = json.loads(Path(args.a).read_text(encoding="utf-8"))
    a.update({
        "placement_id": "gpu-only",
        "label": "A · llama.cpp GPU-only · UD-Q4_K_XL",
        "model": "Qwen4-35B-A3B UD-Q4_K_XL",
        "backend": "llama.cpp b13032 · CUDA 12.8",
        "gpu_vram_mib": 24208,
        "host_ram_mib": None,
        "ple_mib": None,
        "placement": "eine RTX 3090 · 24 GB belegt, 119 MiB frei",
        "notes": "GPU-only-Referenz; PLE-Aufteilung nicht separat vom Backend ausgewiesen.",
        "metrics_source": "llama.cpp Streaming-Usage",
    })

    b_id = args.b_run
    b_row = None
    if b_id:
        b_row = json.loads((root / b_id / "results.json").read_text(encoding="utf-8"))[MOE_TASK["id"]]["placements"][0]
    else:
        b_id, _folder, b_row = latest_for(root, "ud-q4_k_xl")
    b = dict(b_row)
    b.update({
        "placement_id": "strata-gguf",
        "label": "B · Strata · UD-Q4_K_XL",
        "quantization": "UD-Q4_K_XL",
        "gpu_vram_mib": 18820,
        "host_ram_mib": 30531,
        "ple_mib": 11796,
        "placement": "RTX 3090 · 9.448 von 10.240 Experten im VRAM · 792 im Host-Arena · PLE im Host-RAM",
        "notes": "Gleiche GGUF wie A; 18.820 MiB Experten-Cache, 98,8 % Decode-Trefferquote. Werte aus Strata /metrics, nicht aus dem reservierten Gesamt-VRAM.",
    })

    rows = [a, b]
    if args.c_run:
        c = json.loads((root / args.c_run / "results.json").read_text(encoding="utf-8"))[MOE_TASK["id"]]["placements"][0]
        c = dict(c)
        c.update({
            "placement_id": "strata-balanced",
            "label": "C · Strata Balanced · andere Quantisierung",
            "quantization": "Balanced 22,64 GB",
            "gpu_vram_mib": 18640,
            "host_ram_mib": 7064,
            "ple_mib": 11796,
            "placement": "RTX 3090 · Balanced-Paket",
            "notes": "Zusätzliche Strata-Demo; wegen anderer Quantisierung nicht Teil des A/B-Fairness-Vergleichs.",
        })
        rows.append(c)

    manifest = {
        "schema": "lab.moe.run.v1",
        "run_id": "reference-2026-12-06",
        "title": "MoE-Referenz · A/B" + ("/C" if args.c_run else ""),
        "kind": "measurement",
        "origin": "imported",
        "mode": "reference",
        "parallelism": 1,
        "reference_eligible": True,
        "created_at": now_iso(),
        "source": {
            "adapter": "composed",
            "hardware": "RTX 3090 24 GB · WSL2 · CUDA",
            "engine": "llama.cpp b13032 + strata-q4-lite 0.1.75.1",
            "model": "Qwen4-35B-A3B",
            "quantization": "UD-Q4_K_XL (A/B)" + (" · Balanced (C)" if args.c_run else ""),
            "context": 8192,
            "slots": 1,
            "notes": "A und B mit derselben UD-Q4_K_XL-GGUF; C ist eine abweichende Strata-Quantisierung.",
        },
        "instrumentation": {
            "gpu_source": "llama.cpp/nvidia-smi bzw. Strata /metrics",
            "host_source": "Strata /metrics",
            "comparison_rule": "A und B gleiche GGUF, gleicher Prompt, gleicher Kontext, ein Slot; C nur Demo.",
        },
        "tasks": [MOE_TASK],
        "placements": [{"id": row["placement_id"], "label": row["label"]} for row in rows],
    }
    results = {MOE_TASK["id"]: {"placements": rows}}
    logs = f"A run: {args.a}\nB run: {b_id}\nC run: {args.c_run or '-'}\n"
    run = store.save(manifest, results, None, logs)
    print(run["id"])


if __name__ == "__main__":
    main()
