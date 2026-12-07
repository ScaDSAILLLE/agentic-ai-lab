#!/usr/bin/env python3
"""Create clearly labelled preview packages for UI development and tests.

These are not hardware measurements. The gateway keeps them in fixtures/ and
never treats them as reference-eligible.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from runstore import write_json
from workshop_tasks import KV_TASKS, KV_VARIANTS, MOE_TASK

CREATED = "2026-12-06T18:30:00+01:00"


def kv_series(prompt_tokens, answer_tokens, budget):
    if not budget:
        return {
            "tokens": [0, answer_tokens],
            "kv_entries": [prompt_tokens, prompt_tokens + answer_tokens],
            "evictions": [],
            "source": "Preview-Fixture",
            "x_unit": "generated_tokens",
        }
    tokens = [0]
    entries = [prompt_tokens]
    evictions = []
    for token in range(2100, answer_tokens + 1, 130):
        if token <= prompt_tokens:
            continue
        before = budget + 128
        tokens.extend([token, token])
        entries.extend([before, budget])
        evictions.append(token)
    if answer_tokens > tokens[-1]:
        tokens.append(answer_tokens)
        entries.append(budget + max(0, answer_tokens - tokens[-2]))
    return {
        "tokens": tokens,
        "kv_entries": entries,
        "evictions": evictions,
        "source": "Preview-Fixture · eviction events simulated",
        "x_unit": "generated_tokens_estimate",
    }


def kv_events(prompt_tokens, answer_tokens, budget):
    if not budget:
        return []
    events = []
    for token in range(2100, answer_tokens + 1, 130):
        events.append({
            "step": token + 1,
            "token": token,
            "before": budget + 128,
            "after": budget,
            "removed": 128,
            "reclaimed_blocks": 8,
            "reason": "kv_compacted:per_head",
        })
    return events


def kv_result(variant, prompt_tokens, answer_tokens, decode_tps, correct, answer):
    budget = variant["budget_tokens"]
    events = kv_events(prompt_tokens, answer_tokens, budget)
    occupied = prompt_tokens + answer_tokens
    return {
        "task_id": None,
        "variant_id": variant["id"],
        "method": variant["method"],
        "budget_tokens": budget,
        "status": "complete",
        "error": None,
        "answer": answer,
        "reference_answer": None,
        "correct": correct,
        "prompt_tokens": prompt_tokens,
        "answer_tokens": answer_tokens,
        "decode_tps": decode_tps,
        "kv_peak": min(occupied, budget + 128) if budget else occupied,
        "evictions": len(events),
        "evicted_tokens": sum(event["removed"] for event in events),
        "events": events,
        "truncated": False,
        "kv_unit": "entries",
        "metrics_source": "Preview-Fixture · keine Hardwaremessung",
        "backend": {"label": "Preview", "budget_includes_prompt": True},
    }

def write_kv_preview():
    short_answer = "Demo-Antwort 70. Antwort: 70"
    long_answer = "Demo-Antwort 259. Antwort: 259"
    results = {
        "aime25-01": {
            "full": kv_result(KV_VARIANTS[0], 117, 860, 48.2, True, short_answer),
            "2048": kv_result(KV_VARIANTS[1], 117, 840, 55.1, True, short_answer),
        },
        "aime25-11": {
            "full": kv_result(KV_VARIANTS[0], 340, 4200, 44.0, True, long_answer),
            "2048": kv_result(KV_VARIANTS[1], 340, 4100, 53.7, True, long_answer),
        },
    }
    for task_id, task in {task["id"]: task for task in KV_TASKS}.items():
        for variant_id, result in results[task_id].items():
            result["task_id"] = task_id
            result["reference_answer"] = task["reference_answer"]
    series = {
        "aime25-01": {
            "full": kv_series(117, 860, None),
            "2048": kv_series(117, 840, 2048),
        },
        "aime25-11": {
            "full": kv_series(340, 4200, None),
            "2048": kv_series(340, 4100, 2048),
        },
    }
    folder = ROOT / "fixtures" / "kv" / "preview-2026-12-06"
    write_json(folder / "results.json", results)
    write_json(folder / "series.json", series)
    (folder / "logs.txt").write_text(
        "Preview fixture only. Replace with a verified TriAttention run under runs/kv/.\n",
        encoding="utf-8",
    )
    manifest = {
        "schema": "lab.kv.run.v1",
        "run_id": "preview-2026-12-06",
        "title": "Testvorschau · TriAttention",
        "kind": "preview",
        "origin": "fixture",
        "reference_eligible": False,
        "created_at": CREATED,
        "source": {
            "adapter": "preview-fixture",
            "model": "Qwen3-8B",
            "engine": "TriAttention (Zielbetrieb)",
            "commit": "nicht gemessen",
            "hardware": "keine Hardwaremessung",
            "software": "Preview-Daten für UI und Tests",
            "notes": "Testdaten. Nicht für Workshop-Entscheidungen verwenden.",
        },
        "instrumentation": {
            "kv_unit": "entries",
            "budget_includes_prompt": True,
            "prefix_reuse": False,
            "sampling": {"temperature": 0, "seed": 42},
        },
        "tasks": list(KV_TASKS),
        "variants": list(KV_VARIANTS),
        "files": {"results": "results.json", "series": "series.json", "logs": "logs.txt"},
    }
    write_json(folder / "manifest.json", manifest)


def write_moe_preview():
    task = dict(MOE_TASK)
    rows = [
        {
            "task_id": task["id"],
            "placement_id": "gpu-only",
            "label": "A · GPU-only Referenz-Engine",
            "backend": "Referenz-Engine",
            "model": "Qwen4-35B-A3B · Unsloth UD-Q4_K_XL",
            "quantization": "UD-Q4_K_XL",
            "placement": "eine RTX 3090, kein Host-Offload",
            "status": "oom",
            "status_detail": "Reproduzierbarer CUDA-OOM beim Laden; keine Platzierung bestätigt.",
            "gpu_vram_mib": None,
            "host_ram_mib": None,
            "ple_mib": None,
            "ttft_ms": None,
            "decode_tps": None,
            "answer": None,
            "reference_answer": task["reference"],
            "evaluation": task["evaluation"],
            "metrics_source": "Preview-Fixture · keine Hardwaremessung",
            "source": "preview",
            "log_excerpt": "cudaMalloc failed while loading expert weights (preview text)",
            "notes": "OOM ist ein gültiges Demo-Ergebnis; Durchsatz bleibt leer.",
        },
        {
            "task_id": task["id"],
            "placement_id": "strata-balanced",
            "label": "B · Strata Balanced",
            "backend": "Strata 0.2.28 · strata-q4-lite 0.1.75.1",
            "model": "Qwen4-35B-A3B · Balanced",
            "quantization": "Balanced 22,64 GB",
            "placement": "RTX 3090 2 + Host-RAM + separate PLE-Tabelle",
            "status": "complete",
            "status_detail": "Start, Platzierung und Antwort im selben Lauf beobachtet.",
            "gpu_vram_mib": 23100,
            "host_ram_mib": 12500,
            "ple_mib": 11796,
            "ttft_ms": 1820,
            "decode_tps": 24.8,
            "answer": (
                "Schritt 1: Sensor B und CPU-Last aufnehmen. Schritt 2: Schichtjournal "
                "und Bereitschaft prüfen. Schritt 3: Prüfziffer 4060 nennen. Schritt 4: "
                "Zeit, Rolle und Beobachtung dokumentieren. Schritt 5: Ergebnis bestätigen."
            ),
            "reference_answer": task["reference"],
            "evaluation": task["evaluation"],
            "metrics_source": "Preview-Fixture · keine Hardwaremessung",
            "source": "preview",
            "log_excerpt": "experts: GPU + RAM; PLE loaded from host (preview text)",
            "notes": "Balanced ist laut Modellkarte für 24 GB empfohlen.",
            "memory_segments": [
                {"label": "Gewichte / Experten im VRAM", "mib": 23100},
                {"label": "Prozess- und Puffer-RAM", "mib": 12500},
                {"label": "PLE-Tabelle auf Host", "mib": 11796},
            ],
        },
        {
            "task_id": task["id"],
            "placement_id": "strata-ultra",
            "label": "C · Strata Ultra (optional)",
            "backend": "Strata 0.2.28 · strata-q4-lite 0.1.75.1",
            "model": "Qwen4-35B-A3B · Ultra",
            "quantization": "Ultra 28,08 GB",
            "placement": "nicht gestartet",
            "status": "not_run",
            "status_detail": "Nicht Teil der Vorprobe; eine eigene Quantisierung braucht einen eigenen Lauf.",
            "gpu_vram_mib": None,
            "host_ram_mib": None,
            "ple_mib": 11796,
            "ttft_ms": None,
            "decode_tps": None,
            "answer": None,
            "reference_answer": task["reference"],
            "evaluation": task["evaluation"],
            "metrics_source": "nicht gemessen",
            "source": "preview",
            "log_excerpt": None,
            "notes": "Kein Durchsatzvergleich ohne erfolgreichen Lauf.",
        },
    ]
    folder = ROOT / "fixtures" / "moe" / "preview-2026-12-06"
    results = {task["id"]: {"placements": rows}}
    write_json(folder / "results.json", results)
    (folder / "logs.txt").write_text(
        "Preview fixture only. Replace with a verified Strata/GPU-only comparison under runs/moe/.\n",
        encoding="utf-8",
    )
    manifest = {
        "schema": "lab.moe.run.v1",
        "run_id": "preview-2026-12-06",
        "title": "Testvorschau · Qwen4 auf einer RTX 3090",
        "kind": "preview",
        "origin": "fixture",
        "reference_eligible": False,
        "created_at": CREATED,
        "source": {
            "adapter": "preview-fixture",
            "hardware": "keine Hardwaremessung",
            "engine": "Strata 0.2.28 / strata-q4-lite 0.1.75.1",
            "model": "Qwen4-35B-A3B",
            "quantization": "Balanced 22,64 GB · Ultra 28,08 GB",
            "context": 8192,
            "slots": 1,
            "notes": "Testdaten. Nicht für Workshop-Entscheidungen verwenden.",
        },
        "instrumentation": {
            "gpu_source": "Preview-Fixture",
            "host_source": "Preview-Fixture",
            "comparison_rule": "Durchsatz nur bei erfolgreichem Lauf; sonst leer.",
        },
        "tasks": [task],
        "placements": [{"id": row["placement_id"], "label": row["label"]} for row in rows],
        "files": {"results": "results.json", "logs": "logs.txt"},
    }
    write_json(folder / "manifest.json", manifest)


if __name__ == "__main__":
    write_kv_preview()
    write_moe_preview()
    print("preview fixtures written")
