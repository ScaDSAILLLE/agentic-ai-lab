import json
import os
import runpy
import sys
import threading
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import server
from backends import StrataBackend, TriAttentionBackend
from runstore import RunStore
from runtime import Lane
from workshop_tasks import MOE_TASK

ROOT = Path(__file__).resolve().parents[1]


class Quiet(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def json(self, value, status=200):
        data = json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class KvMock(Quiet):
    calls = []

    def do_GET(self):
        if self.path == "/health":
            self.json({"ok": True, "model": "Qwen3-8B"})
        else:
            self.json({}, 404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length))
        KvMock.calls.append(body)
        variant = body["variant"]
        budget = variant["budget_tokens"]
        answer = 900 if variant["id"] == "full" else 840
        occupied = 120 + answer
        self.json({
            "status": "complete",
            "answer": "Antwort: 70",
            "prompt_tokens": 120,
            "answer_tokens": answer,
            "decode_tps": 50.0 + len(variant["id"]),
            "kv_peak": min(occupied, budget) if budget else occupied,
            "evictions": 1 if budget and occupied > budget else 0,
            "series": {
                "tokens": [0, 400, answer],
                "kv_entries": [120, min(120 + 400, budget) if budget else 520, min(occupied, budget) if budget else occupied],
                "evictions": [budget] if budget and occupied > budget else [],
            },
            "kv_unit": "entries",
            "correct": True,
        })


class StrataMock(Quiet):
    model = "Qwen4-35B-A3B-Strata"

    def do_GET(self):
        if self.path == "/health":
            self.json({"status": "ok", "loaded": True})
        elif self.path == "/v1/models":
            self.json({"data": [{"id": self.model}]})
        elif self.path == "/metrics":
            self.json({"hit_rate": 0.91, "ram_used_bytes": 123456})
        else:
            self.json({}, 404)

    def do_POST(self):
        payload = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        request = json.loads(payload)
        assert request["stream"] is True
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for event in (
            {"choices": [{"delta": {"content": "Antwort "}}]},
            {"choices": [{"delta": {"content": "der Leitstelle."}}]},
            {"choices": [{"delta": {}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 71, "completion_tokens": 6}},
        ):
            self.wfile.write(("data: " + json.dumps(event) + "\n\n").encode())
            self.wfile.flush()
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()


class OldModelMock(StrataMock):
    model = "models/Qwen3-30B-A3B-Q4_K_M.gguf"


class StrataJsonChatMock(StrataMock):
    def do_GET(self):
        if self.path == "/v1/models":
            self.json({"data": [{"id": "default"}, {"id": self.model}]})
        else:
            super().do_GET()

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if body.get("model") != self.model or "stream_options" in body:
            self.json({"error": "unsupported request"}, 400)
            return
        self.json({"choices": [{"message": {"content": "Hallo!"}, "finish_reason": "stop"}]})


def start(handler):
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd, f"http://127.0.0.1:{httpd.server_port}"


def get_json(url):
    with urllib.request.urlopen(url, timeout=10) as response:
        return json.load(response)


def post_events(url, payload):
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    events = []
    with urllib.request.urlopen(request, timeout=20) as response:
        for line in response:
            if line.strip():
                events.append(json.loads(line))
    return events


class BackendTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kv, cls.kv_url = start(KvMock)
        cls.strata, cls.strata_url = start(StrataMock)
        cls.old, cls.old_url = start(OldModelMock)

    @classmethod
    def tearDownClass(cls):
        for httpd in (cls.kv, cls.strata, cls.old):
            httpd.shutdown()
            httpd.server_close()

    def test_kv_backend_normalizes_series(self):
        backend = TriAttentionBackend(self.kv_url)
        self.assertTrue(backend.status()["available"])
        result = backend.run(
            {"id": "aime25-11", "prompt": "x", "reference_answer": "259"},
            {"id": "2048", "label": "TriAttention · 2.048", "method": "triattention", "budget_tokens": 2048},
        )
        self.assertEqual(result["status"], "complete")
        self.assertEqual(result["kv_unit"], "entries")
        self.assertIn("tokens", result["series"])

    def test_kv_backend_missing_url_is_waiting(self):
        self.assertFalse(TriAttentionBackend("").status()["available"])

    def test_strata_rejects_wrong_model(self):
        status = StrataBackend(self.old_url).status()
        self.assertFalse(status["available"])
        self.assertIn("erwartet", status["detail"])

    def test_strata_stream_and_metrics(self):
        backend = StrataBackend(self.strata_url)
        self.assertTrue(backend.status()["available"])
        result = backend.run({"id": "assistant-brief", "prompt": "Prüfe.", "reference": "fünf Schritte"})
        self.assertEqual(result["status"], "complete")
        self.assertIn("Leitstelle", result["answer"])
        self.assertEqual(result["prompt_tokens"], 71)
        self.assertEqual(result["answer_tokens"], 6)
        self.assertEqual(result["backend_metrics"]["hit_rate"], 0.91)


class StoreTests(unittest.TestCase):
    def test_preview_is_loaded_and_not_reference_eligible(self):
        store = RunStore(ROOT / "runs" / "kv", ROOT / "fixtures" / "kv")
        preview = store.latest_preview()
        self.assertIsNotNone(preview)
        self.assertEqual(preview["kind"], "preview")
        self.assertFalse(preview["reference_eligible"])
        self.assertIn("aime25-11", preview["results"])

    def test_gpu_oom_recording_requires_evidence_and_has_no_timing(self):
        classify = runpy.run_path(str(ROOT / "scripts" / "record-moe-gpu-only.py"))["gpu_start_failure"]
        for log in ("health check timed out", "invalid GGUF format", "host malloc: out of memory"):
            with self.assertRaises(ValueError):
                classify(log, MOE_TASK, "GGUF", "llama.cpp", 8192)
        outcome = classify("ggml_backend_cuda: CUDA error: out of memory", MOE_TASK, "GGUF", "llama.cpp", 8192)
        self.assertEqual(outcome["status"], "oom")
        self.assertEqual(outcome["error_phase"], "startup")
        self.assertNotIn("decode_tps", outcome)

    def test_composed_gpu_oom_and_strata_pair_keeps_unmeasured_fields_empty(self):
        recorder = ROOT / "scripts" / "record-moe-gpu-only.py"
        composer = ROOT / "scripts" / "compose-moe-reference.py"
        classify = runpy.run_path(str(recorder))["gpu_start_failure"]
        with TemporaryDirectory() as work:
            store = RunStore(Path(work) / "moe")
            model = "Qwen4-35B-A3B UD-Q4_K_XL"
            a = classify("CUDA error: out of memory", MOE_TASK, model, "llama.cpp", 8192)
            failure = Path(work) / "gpu-oom.json"
            failure.write_text(json.dumps(a), encoding="utf-8")
            b = {"placement_id": "strata-live", "status": "complete", "model": model, "ttft_ms": 450}
            store.save({"run_id": "strata-live", "kind": "measurement", "source": {"context": "8192"}},
                       {MOE_TASK["id"]: {"placements": [b]}})
            with patch.dict(os.environ, {"LAB_RUNS_ROOT": work}), patch.object(
                sys, "argv", [str(composer), "--a", str(failure), "--b-run", "strata-live"]
            ):
                runpy.run_path(str(composer), run_name="__main__")
            pair = store.latest_measurement(matches=server.is_moe_reference)
            first, second = pair["results"][MOE_TASK["id"]]["placements"]
            self.assertEqual((first["status"], second["status"]), ("oom", "complete"))
            self.assertNotIn("gpu_vram_mib", first)
            self.assertNotIn("host_ram_mib", second)
            self.assertEqual(second["ttft_ms"], 450)


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kv, cls.kv_url = start(KvMock)
        cls.strata, cls.strata_url = start(StrataMock)
        cls.temp = TemporaryDirectory()
        cls.original = {
            "KV_BACKEND": server.KV_BACKEND,
            "MOE_BACKEND": server.MOE_BACKEND,
            "KV_STORE": server.KV_STORE,
            "MOE_STORE": server.MOE_STORE,
            "LANES": server.LANES,
            "TTS_ENDPOINTS": server.TTS_ENDPOINTS,
        }
        server.KV_BACKEND = TriAttentionBackend(cls.kv_url)
        server.MOE_BACKEND = StrataBackend(cls.strata_url)
        server.KV_STORE = RunStore(Path(cls.temp.name) / "kv", ROOT / "fixtures" / "kv")
        server.MOE_STORE = RunStore(Path(cls.temp.name) / "moe", ROOT / "fixtures" / "moe")
        server.LANES = {"kv": Lane(4), "moe": Lane(4)}
        server.TTS_ENDPOINTS = {"sopro": "http://127.0.0.1:9", "omnivoice": "http://127.0.0.1:9"}
        cls.app = ThreadingHTTPServer(("127.0.0.1", 0), server.LabHandler)
        threading.Thread(target=cls.app.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.app.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.app.shutdown()
        cls.app.server_close()
        for httpd in (cls.kv, cls.strata):
            httpd.shutdown()
            httpd.server_close()
        cls.temp.cleanup()
        for name, value in cls.original.items():
            setattr(server, name, value)

    def test_status_exposes_modes_and_queue(self):
        status = get_json(self.base + "/api/status")
        self.assertEqual(status["kv"]["mode"], "live")
        self.assertEqual(status["moe"]["mode"], "live")
        self.assertEqual(status["sopro"]["mode"], "waiting")
        self.assertIn("queue", status["kv"])
        self.assertIsNotNone(status["kv"]["preview"])
        self.assertIsNotNone(status["moe"]["preview"])

    def test_data_includes_preview_and_tasks(self):
        data = get_json(self.base + "/api/kv/data")
        self.assertEqual(data["station"], "kv")
        self.assertEqual(len(data["tasks"]), 2)
        self.assertEqual(data["preview"]["kind"], "preview")
        self.assertTrue(data["live"]["available"])

    def test_live_kv_saves_measurement(self):
        events = post_events(self.base + "/api/kv", {"task_id": "aime25-11"})
        self.assertEqual([event["kind"] for event in events].count("variant_result"), 2)
        run = next(event["run"] for event in events if event["kind"] == "run")
        self.assertEqual(run["kind"], "measurement")
        self.assertTrue(run["reference_eligible"])
        self.assertEqual(set(run["results"]["aime25-11"]), {"full", "2048"})
        self.assertIsNotNone(server.KV_STORE.latest_measurement())

    def test_live_moe_saves_measurement(self):
        events = post_events(self.base + "/api/moe", {"task_id": "assistant-brief"})
        run = next(event["run"] for event in events if event["kind"] == "run")
        placement = run["results"]["assistant-brief"]["placements"][0]
        self.assertEqual(run["kind"], "measurement")
        self.assertEqual(placement["status"], "complete")
        self.assertIsNotNone(server.MOE_STORE.latest_measurement())

    def test_strata_chat_streams_text_without_storing_a_benchmark(self):
        previous = server.MOE_STORE.latest_measurement()
        messages = [{"role": "user", "content": "Hallo"}, {"role": "assistant", "content": "Hi"},
                    {"role": "user", "content": "Sag mehr"}]
        events = post_events(self.base + "/api/moe/chat", {"messages": messages})
        self.assertEqual(events[0]["kind"], "started")
        self.assertEqual("".join(e["delta"] for e in events if e["kind"] == "text"), "Antwort der Leitstelle.")
        self.assertEqual(events[-1]["answer"], "Antwort der Leitstelle.")
        self.assertEqual(server.MOE_STORE.latest_measurement(), previous)

    def test_strata_chat_rejects_non_text_roles(self):
        with self.assertRaises(urllib.error.HTTPError) as caught:
            post_events(self.base + "/api/moe/chat", {"messages": [{"role": "system", "content": "test"}]})
        self.assertEqual(caught.exception.code, 400)
        caught.exception.close()

    def test_strata_chat_accepts_json_and_selects_qwen4_after_a_generic_alias(self):
        backend, url = start(StrataJsonChatMock)
        try:
            with patch.object(server, "MOE_BACKEND", StrataBackend(url)):
                events = post_events(self.base + "/api/moe/chat", {
                    "messages": [{"role": "user", "content": "Hallo"}],
                })
            self.assertEqual(events[1], {"kind": "text", "delta": "Hallo!"})
            self.assertEqual(events[-1]["kind"], "result")
        finally:
            backend.shutdown()
            backend.server_close()

    def test_strata_chat_reports_model_mismatch_as_distinct_error(self):
        backend, url = start(OldModelMock)
        try:
            with patch.object(server, "MOE_BACKEND", StrataBackend(url)):
                events = post_events(self.base + "/api/moe/chat", {
                    "messages": [{"role": "user", "content": "Hallo"}],
                })
            self.assertEqual(events[-1]["code"], "strata_model")
        finally:
            backend.shutdown()
            backend.server_close()

    def test_workshop_moe_reference_survives_new_study_run(self):
        server.MOE_STORE.save({
            "run_id": "workshop-ab", "kind": "measurement", "created_at": "2000-01-01",
            "tasks": [MOE_TASK],
        }, {MOE_TASK["id"]: {"placements": [{"placement_id": "gpu-only", "status": "oom"},
                                               {"placement_id": "strata-gguf", "status": "complete"}]}})
        events = post_events(self.base + "/api/moe", {"task_id": "study-notes"})
        new_run = next(event["run"] for event in events if event["kind"] == "run")
        self.assertIn("study-notes", new_run["results"])
        workshop = get_json(self.base + "/api/moe/data?workshop=1")
        self.assertEqual(workshop["reference"]["id"], "workshop-ab")
        self.assertEqual(workshop["recording"]["id"], new_run["id"])
        self.assertNotIn("reference", get_json(self.base + "/api/moe/data"))

    def test_unavailable_backend_returns_503(self):
        previous = server.KV_BACKEND
        server.KV_BACKEND = TriAttentionBackend("http://127.0.0.1:9")
        try:
            with self.assertRaises(urllib.error.HTTPError) as caught:
                post_events(self.base + "/api/kv", {"task_id": "aime25-01"})
            self.assertEqual(caught.exception.code, 503)
            caught.exception.close()
        finally:
            server.KV_BACKEND = previous


class PageTests(unittest.TestCase):
    def test_station_pages_name_the_target_backends(self):
        for path, markers in {
            "web/index.html": ("TriAttention", "Qwen4-35B-A3B", "Betriebsplan"),
            "apps/kv-cache/index.html": ("TriAttention", "Full Attention", "2.048", "Eviction-Verlauf"),
            "apps/moe-strata/index.html": ("Strata", "GPU-only", "PLE", "OOM"),
            "apps/tts/index.html": ("Sopro", "OmniVoice", "Real-Time Factor"),
        }.items():
            text = (ROOT / path).read_text(encoding="utf-8")
            for marker in markers:
                self.assertIn(marker, text, path)

    def test_old_llama_payloads_are_not_in_station_pages(self):
        for path in ("apps/kv-cache/index.html", "apps/moe-strata/index.html"):
            text = (ROOT / path).read_text(encoding="utf-8")
            self.assertNotIn("Betriebsanleitung", text)
            self.assertNotIn("Expert-Cache", text)


if __name__ == "__main__":
    unittest.main()
