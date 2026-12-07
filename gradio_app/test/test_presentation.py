from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from modules.presentation import (  # noqa: E402
    kv_rows,
    number,
    strata_rows,
    tts_reading,
    tts_rows,
)


def test_number_uses_german_grouping():
    assert number(8192) == "8.192"
    assert number(38.94, 1) == "38,9"
    assert number(None) == "—"


def test_kv_rows_keep_status_and_evictions():
    run = {
        "variants": [
            {"id": "full", "label": "Full Attention", "budget_tokens": None},
            {"id": "2048", "label": "TriAttention · 2.048", "budget_tokens": 2048},
        ],
        "results": {
            "aime25-11": {
                "full": {"prompt_tokens": 258, "answer_tokens": 8192, "status": "truncated"},
                "2048": {
                    "prompt_tokens": 258,
                    "answer_tokens": 8192,
                    "status": "truncated",
                    "evictions": 50,
                    "kv_peak": 2176,
                    "decode_tps": 38.0,
                },
            }
        },
        "series": {},
    }
    rows = kv_rows(run, "aime25-11")
    assert rows[0][0] == "Full Attention"
    assert rows[1][0] == "TriAttention · 2.048"
    assert rows[1][6] == "50"
    assert rows[1][7] == "abgeschnitten"


def test_strata_rows_report_gpu_and_host_memory_separately():
    run = {
        "results": {
            "assistant-brief": {
                "placements": [
                    {
                        "placement_id": "gpu-only",
                        "label": "A · GPU-only",
                        "status": "complete",
                        "gpu_vram_mib": 24208,
                        "host_ram_mib": None,
                    },
                    {
                        "placement_id": "strata-gguf",
                        "label": "B · Strata",
                        "status": "complete",
                        "gpu_vram_mib": 18820,
                        "host_ram_mib": 30531,
                    },
                ]
            }
        }
    }
    rows = strata_rows(run, "assistant-brief")
    assert rows[0][2] == "24.208 MiB"
    assert rows[0][3] == "—"
    assert rows[1][2] == "18.820 MiB"
    assert rows[1][3] == "30.531 MiB"


def test_tts_rows_mark_unreachable_worker_without_fake_numbers():
    rows = tts_rows(
        {
            "sopro": {
                "mode": "stream",
                "first_audio_ms": 705,
                "synthesis_ms": 9914,
                "rtf": 0.479,
                "audio_s": 20.68,
            },
            "omnivoice": {"mode": "batch", "error": "Nicht erreichbar."},
        }
    )
    assert rows[0][4] == "0,479"
    assert rows[1][6].startswith("Fehler:")
    assert tts_reading({"sopro": {"synthesis_ms": 9914}}).startswith(
        "Nur Sopro"
    )
