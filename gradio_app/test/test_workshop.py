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


def test_kv_task_switch_replaces_plot_and_reading(monkeypatch):
    long, short = triattention_tab.LONG, triattention_tab.SHORT
    runs = {long: kv_run(long, 3000, [1960]), short: kv_run(short, 700, [])}
    monkeypatch.setattr(triattention_tab.GATEWAY, "kv_data", lambda task: {"recording": runs[task]})
    large = triattention_tab.load_comparison(long)
    control = triattention_tab.load_comparison(short)
    assert tuple(large[1]["value"].data[0].x) == (0, 3000)
    assert tuple(control[1]["value"].data[0].x) == (0, 700)
    assert large[1]["value"].data[-1].name == "Erste Eviction"
    assert "1.960" in large[3]
    assert "keine Einträge entfernt" in control[3]
    assert "Antwortqualität offen" in large[3]


def test_reported_kv_run_separates_cache_savings_and_speed():
    task = triattention_tab.LONG
    run = kv_run(task, 8192, [1960])
    run["results"][task]["full"].update(kv_peak=8450, decode_tps=38.0)
    run["results"][task]["2048"].update(kv_peak=2176, decode_tps=36.2, evictions=50)
    rows, observation = kv_summary(run, task)
    assert "74,2 % weniger" in observation
    assert "38,0 → 36,2" in observation
    assert "langsamer" in observation
    assert rows[1][-1] == "Ausgabelimit erreicht"


def test_kv_missing_telemetry_and_preview_do_not_create_hardware_curves(monkeypatch):
    task = triattention_tab.LONG
    run = kv_run(task, 3000, [1960])
    assert kv_plot({**run, "series": {}}, task) is None
    monkeypatch.setattr(triattention_tab.GATEWAY, "kv_data", lambda _: {"preview": {**run, "kind": "preview"}})
    result = triattention_tab.load_comparison(task)
    assert "veröffentlichte Benchmark" in result[0]
    assert not result[1]["visible"]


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
    result = strata_tab.load_comparison()
    assert not result[1]["visible"]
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
    result = tts_tab.recorded()
    assert result[0].startswith("Aufzeichnung")
    assert result[3]["value"] == b"approved wav"


def test_chat_keeps_recent_text_turns_within_gateway_limit():
    history = [{"role": role, "content": content} for _ in range(5) for role, content in
               (("user", "Eine Frage"), ("assistant", "Eine Antwort"))]
    assert len(strata_tab.chat_payload("Nachfrage", history)) == 7
    history[-1]["content"] = "ä" * 4000
    assert strata_tab.chat_payload("Nachfrage", history) == [{"role": "user", "content": "Nachfrage"}]
    with pytest.raises(ValueError):
        strata_tab.chat_payload("x" * 801, [])


def test_tts_compares_only_equal_inputs():
    row = {"first_audio_ms": 600, "synthesis_ms": 1900, "rtf": 0.3}
    a = {"text": "Text A", "metrics": row}
    b = {"text": "Text B", "metrics": row}
    assert not tts_tab.live_results(a, b)[1]["visible"]
    assert tts_tab.live_results(a, a)[1]["visible"]


def test_live_chat_and_synthesis_share_the_workshop_queue():
    from app import demo
    from config import QUEUE_SIZE

    handlers = [fn for fn in demo.fns.values() if fn.api_name in {
        "workshop_qwen4", "generate_sopro", "generate_omni", "live_comparison",
    }]
    assert len(handlers) == 4
    assert {fn.concurrency_id for fn in handlers} == {"workshop-live"}
    assert all(fn.queue and fn.concurrency_limit == 1 for fn in handlers)
    assert 1 <= QUEUE_SIZE <= 5
