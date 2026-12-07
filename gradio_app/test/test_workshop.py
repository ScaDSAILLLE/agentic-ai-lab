from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from gradio_ui import strata_tab, triattention_tab, tts_tab  # noqa: E402
from modules.comparisons import (  # noqa: E402
    kv_plot,
    kv_summary,
    speech_observation,
    strata_observation,
    strata_table,
)
from modules.gateway import GatewayError  # noqa: E402
from modules.speech import TEXT, load_recording, speech_runs  # noqa: E402


def kv_run(task: str, end: int, evictions: list[int]) -> dict:
    return {
        "kind": "measurement",
        "variants": [{"id": "full"}, {"id": "2048", "budget_tokens": 2048}],
        "results": {task: {
            "full": {"status": "truncated", "kv_peak": end + 100},
            "2048": {"status": "truncated", "evictions": len(evictions), "kv_peak": min(end + 100, 2048)},
        }},
        "series": {task: {
            "full": {"tokens": [0, end], "kv_entries": [100, end + 100]},
            "2048": {"tokens": [0, *evictions, end], "kv_entries": [100, *[2000 for _ in evictions], min(end + 100, 2048)],
                     "evictions": evictions, "x_unit": "generated_tokens_estimate"},
        }},
    }


def test_kv_task_switch_replaces_plot_and_feedback_snapshot(monkeypatch):
    long, short = triattention_tab.LONG, triattention_tab.SHORT
    runs = {long: kv_run(long, 3000, [1960]), short: kv_run(short, 700, [])}
    monkeypatch.setattr(triattention_tab.GATEWAY, "kv_data", lambda task: {"recording": runs[task]})
    large = triattention_tab.load_comparison(long, "long")
    control = triattention_tab.load_comparison(short, "long")
    assert tuple(large[4]["value"].data[0].x) == (0, 3000)
    assert tuple(control[4]["value"].data[0].x) == (0, 700)
    assert large[4]["value"].data[-1].name == "Erste Eviction"
    assert "1.960" in triattention_tab.transfer_feedback(large[9], "quality")
    assert "keine Einträge entfernt" in triattention_tab.transfer_feedback(control[9], "quality")
    assert "kein Qualitätserhalt" in large[6]


def test_kv_missing_telemetry_and_preview_do_not_create_hardware_curves(monkeypatch):
    task = triattention_tab.LONG
    run = kv_run(task, 3000, [1960])
    assert kv_plot({**run, "series": {}}, task) is None
    monkeypatch.setattr(triattention_tab.GATEWAY, "kv_data", lambda _: {"preview": {**run, "kind": "preview"}})
    result = triattention_tab.load_comparison(task, "long")
    assert "Paper-Übung" in result[0]
    assert not result[4]["visible"]
    assert "40,8 %" in triattention_tab.transfer_feedback(result[9], "3072")


def test_live_kv_updates_after_every_variant(monkeypatch):
    task = triattention_tab.LONG
    run = kv_run(task, 3000, [1960])
    monkeypatch.setattr(triattention_tab.GATEWAY, "kv_data", lambda _: {"live": {"available": True}, "variants": run["variants"]})

    def events(*_):
        for variant in ("full", "2048"):
            yield {"kind": "variant_result", "variant_id": variant,
                   "result": {**run["results"][task][variant], "series": run["series"][task][variant]}}
        yield {"kind": "run", "run": {**run, "origin": "live"}}

    monkeypatch.setattr(triattention_tab, "run_kv", events)
    updates = list(triattention_tab.live_comparison(SimpleNamespace(session_hash="kv-test")))
    assert [len(row[1]["value"].data) for row in updates if row[1].get("value")] == [1, 3, 3]


def test_kv_matching_end_answers_still_only_support_this_task():
    task = triattention_tab.LONG
    run = kv_run(task, 3000, [1960])
    for row in run["results"][task].values():
        row.update(status="complete", correct=True)
    assert "für diese Aufgabe" in kv_summary(run, task)[1]


@pytest.mark.parametrize("status, message", [("oom", "Out of Memory"), ("incompatible", "Format"), ("complete", "GPU-only hat")])
def test_strata_reports_observed_status_without_inventing_oom(status, message):
    rows = [{"placement_id": "gpu-only", "status": status, "error_phase": "startup", "decode_tps": 30},
            {"placement_id": "strata-gguf", "status": "complete", "decode_tps": 15, "host_ram_mib": 8000}]
    run = {"kind": "measurement", "source": {"context": 8192},
           "instrumentation": {"comparison_rule": "gleiche GGUF, gleicher Prompt, gleicher Kontext"}}
    observation = strata_observation(run, rows)
    assert message in observation
    assert ("0,50×" in observation) == (status == "complete")
    assert "×" not in strata_observation({**run, "instrumentation": {}}, rows)
    assert strata_table(rows)[1][3] == "8.000"
    assert "GPU-only-Referenz" in strata_observation(run, rows[1:])


def test_offline_strata_has_no_preview_measurements(monkeypatch):
    def offline():
        raise GatewayError("private host details")

    monkeypatch.setattr(strata_tab.GATEWAY, "moe_data", offline)
    result = strata_tab.load_comparison("active")
    assert not result[2]["visible"]
    assert "private host details" not in result[0]


def test_speech_same_text_both_modes_with_one_worker_down(monkeypatch):
    monkeypatch.setattr("modules.speech.GATEWAY.status", lambda: {"sopro": {"ok": True}, "omnivoice": {"ok": False}})
    calls = []

    def fake_run(text, mode, engines, _):
        calls.append((text, mode, engines))
        return {"sopro": {"audio_path": "test.wav", "first_audio_ms": 30 if mode == "stream" else 100,
                          "synthesis_ms": 120 if mode == "stream" else 100}}

    monkeypatch.setattr("modules.speech.run_tts", fake_run)
    rows = {key: row for key, row in speech_runs(None) if row}
    assert calls == [(TEXT, "batch", ["sopro"]), (TEXT, "stream", ["sopro"])]
    assert rows["omni"]["error"] == "Worker nicht verfügbar"
    assert speech_observation(rows) == "**Erster Block:** Streaming liegt vorn. **Synthese fertig:** Datei liegt vorn."


def test_recorded_speech_uses_fixed_filenames_and_ignores_external_metadata(tmp_path, monkeypatch):
    (tmp_path / "sopro-file.wav").write_bytes(b"approved wav")
    payload = {"text": TEXT, "created_at": "2026-12-07", "results": {"sopro-file": {
        "audio_path": "do not load", "synthesis_ms": 100, "logs": "private",
    }}}
    (tmp_path / "speech.json").write_text(json.dumps(payload), encoding="utf-8")
    assert load_recording(tmp_path)[1] == {"sopro-file": {"audio": b"approved wav", "synthesis_ms": 100}}
    monkeypatch.setattr(tts_tab, "SPEECH_RECORDING_DIR", str(tmp_path))
    result = tts_tab.recorded("first")
    assert result[0].startswith("Aufzeichnung")
    assert result[5]["value"] == b"approved wav"
    assert "audio" not in result[8]["sopro-file"]
