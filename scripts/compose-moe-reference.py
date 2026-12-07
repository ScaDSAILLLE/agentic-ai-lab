#!/usr/bin/env python3
"""Compose the real A/B/C MoE reference run from saved measurements."""

import argparse
import json
import os
from pathlib import Path
from sys import path

ROOT = Path(__file__).resolve().parents[1]
path.insert(0, str(ROOT))
from runstore import RunStore, now_iso
from workshop_tasks import MOE_TASK, task_by_id


def latest_for(root, task, suffix):
    candidates = []
    for results in root.glob("*/results.json"):
        try:
            data = json.loads(results.read_text(encoding="utf-8"))
            row = data[task["id"]]["placements"][0]
        except (OSError, ValueError, KeyError, IndexError):
            continue
        if row.get("placement_id") == "strata-live" and suffix in str(row.get("model", "")).lower():
            candidates.append((results.parent.name, results.parent, row))
    if not candidates:
        raise SystemExit(f"no measurement found for {suffix} in {root}")
    return max(candidates, key=lambda item: item[0])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--a", default="/tmp/moe-gpu-only.json")
    parser.add_argument("--b-run", help="run id with the same UD-Q4_K_XL GGUF")
    parser.add_argument("--c-run", help="optional Balanced run")
    parser.add_argument("--task", default=MOE_TASK["id"], help="task ID used to record A and B")
    args = parser.parse_args()
    task = task_by_id("moe", args.task)
    if not task:
        parser.error("unknown task")
    root = Path(os.getenv("LAB_RUNS_ROOT", str(ROOT / "runs"))) / "moe"
    store = RunStore(root, ROOT / "fixtures" / "moe")

    a = json.loads(Path(args.a).read_text(encoding="utf-8"))
    if a.get("task_id") != task["id"]:
        parser.error("the selected task differs from the GPU-only recording")
    gpu_oom = a.get("status") == "oom"
    context_limit = a.get("context", 8192)
    a.update({
        "placement_id": "gpu-only",
        "label": "A · llama.cpp GPU-only · UD-Q4_K_XL",
    })

    b_id = args.b_run
    b_row = None
    if b_id:
        b_row = json.loads((root / b_id / "results.json").read_text(encoding="utf-8"))[task["id"]]["placements"][0]
    else:
        b_id, _folder, b_row = latest_for(root, task, "ud-q4_k_xl")
    b_source = store.load(root / b_id)["source"]
    same_context = str(b_source.get("context")) == str(context_limit)
    if b_source.get("context") is not None and not same_context:
        parser.error("A and B use different context limits")
    if gpu_oom and (not same_context or b_row.get("status") not in ("complete", "truncated")):
        parser.error("the Strata recording must answer with the same context limit as the GPU-only OOM")
    b = dict(b_row)
    b.update({
        "placement_id": "strata-gguf",
        "label": "B · Strata · UD-Q4_K_XL",
    })
    if "ud-q4_k_xl" not in str(b.get("model", "")).lower() or (
        gpu_oom and "ud-q4_k_xl" not in str(a.get("model", "")).lower()
    ):
        parser.error("A and B must use the same UD-Q4_K_XL GGUF")
    if b_source.get("placement"):
        b.setdefault("placement", b_source["placement"])

    rows = [a, b]
    if args.c_run:
        c = json.loads((root / args.c_run / "results.json").read_text(encoding="utf-8"))[task["id"]]["placements"][0]
        c = dict(c)
        c.update({
            "placement_id": "strata-balanced",
            "label": "C · Strata Balanced · andere Quantisierung",
            "quantization": "Balanced 22,64 GB",
            "placement": "RTX 3090 · Balanced-Paket",
            "notes": "Zusätzliche Strata-Demo; wegen anderer Quantisierung nicht Teil des A/B-Fairness-Vergleichs.",
        })
        rows.append(c)

    manifest = {
        "schema": "lab.moe.run.v1",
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
            "engine": f"{a.get('backend') or 'llama.cpp'} + {b_source.get('engine') or 'Strata'}",
            "model": "Qwen4-35B-A3B",
            "quantization": "UD-Q4_K_XL (A/B)" + (" · Balanced (C)" if args.c_run else ""),
            "context": context_limit,
            "slots": 1,
            "notes": "A und B mit derselben UD-Q4_K_XL-GGUF." + (" C ist eine abweichende Strata-Quantisierung." if args.c_run else ""),
        },
        "instrumentation": {
            "gpu_source": "llama.cpp/nvidia-smi bzw. Strata /metrics",
            "host_source": "Strata /metrics",
            "comparison_rule": ("A und B gleiche GGUF, gleicher Prompt, gleicher Kontext, ein Slot."
                                if same_context else "Kontext von B nicht gemeldet."),
        },
        "tasks": [task],
        "placements": [{"id": row["placement_id"], "label": row["label"]} for row in rows],
    }
    results = {task["id"]: {"placements": rows}}
    logs = f"A run: {args.a}\nB run: {b_id}\nC run: {args.c_run or '-'}\n"
    run = store.save(manifest, results, None, logs)
    print(run["id"])


if __name__ == "__main__":
    main()
