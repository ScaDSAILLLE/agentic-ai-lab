"""Protocol checks for A/B slot isolation and parallel speech requests."""

import concurrent.futures
import json
import threading
import unittest
from contextlib import contextmanager
from http.server import ThreadingHTTPServer
from unittest.mock import patch

from inference import kv_pair
from runtime import Handler, get_json, request
from server import ENDPOINTS, LabHandler


@contextmanager
def serve(handler):
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            worker.join()


class FakeLlama(Handler):
    def do_POST(self):
        data = self.read_json_unlimited()
        if self.path == "/tokenize":
            # Use word IDs as an artificial tokenizer so differences remain observable.
            words = data["content"].split()
            self.send_json({"tokens": [hash(word) % 10000000 for word in words]})
        elif self.path == "/slots/0?action=erase":
            self.server.previous = ()
            self.send_json({"n_erased": 0})
        elif self.path == "/completion":
            previous = self.server.previous if data["cache_prompt"] else ()
            prompt = data["prompt"]
            cached = next(
                (i for i, pair in enumerate(zip(previous, prompt)) if pair[0] != pair[1]),
                min(len(previous), len(prompt)),
            )
            self.server.previous = prompt
            messages = [
                {"content": "Antwort", "stop": False},
                {"content": "", "stop": True, "timings": {
                    "cache_n": cached, "prompt_n": len(prompt) - cached,
                    "prompt_ms": 12, "predicted_ms": 10, "predicted_n": data["n_predict"],
                    "predicted_per_second": 200,
                }},
            ]
            raw = b"".join(b"data: " + json.dumps(event).encode() + b"\n\n" for event in messages)
            self.send_bytes(raw, "text/event-stream")
        else:
            self.send_error(404)

    def read_json_unlimited(self):
        return json.loads(self.rfile.read(int(self.headers["Content-Length"])))

    def log_message(self, *_args):
        pass


class FakeTTS(Handler):
    gate = None

    def do_POST(self):
        body = self.read_json()
        if self.path != "/synthesize":
            self.send_error(404)
            return

        def run(emit):
            self.gate.wait(timeout=4)
            emit({"kind": "started"})
            emit({"kind": "audio", "rate": 24000, "pcm": "AAAAAA=="})
            emit({"kind": "result", "mode": body["mode"]})

        self.stream(run)

    def log_message(self, *_args):
        pass


class QuietLab(LabHandler):
    def log_message(self, *_args):
        pass


class LabTests(unittest.TestCase):
    def test_kv_warm_run_uses_only_exact_prefix(self):
        with serve(FakeLlama) as base:
            early = kv_pair(base, 4096, "early", "warm-first", lambda _: None)
            late = kv_pair(base, 4096, "late", "cold-first", lambda _: None)
        for group in (early, late):
            self.assertEqual(group["cold"]["cached_tokens"], 0)
            self.assertEqual(group["warm"]["cached_tokens"], group["common_prefix_tokens"])
            self.assertEqual(group["warm"]["generated_tokens"], 24)
            self.assertEqual(group["warm"]["answer"], "Antwort")
        self.assertEqual(late["common_prefix_tokens"] - early["common_prefix_tokens"], 4096)

    def test_tts_relays_two_simultaneous_requests(self):
        FakeTTS.gate = threading.Barrier(2)
        with serve(FakeTTS) as sopro, serve(FakeTTS) as omni, serve(QuietLab) as lab:
            with patch.dict(ENDPOINTS, {"sopro": sopro, "omnivoice": omni}):
                def speech(engine, mode):
                    with request(lab + "/api/tts/" + engine, {"text": "Test.", "mode": mode}) as response:
                        return [json.loads(line) for line in response]

                with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                    a = pool.submit(speech, "sopro", "stream")
                    b = pool.submit(speech, "omnivoice", "batch")
                    for future, mode in ((a, "stream"), (b, "batch")):
                        events = future.result(timeout=6)
                        self.assertEqual([x["kind"] for x in events], ["started", "audio", "result"])
                        self.assertEqual(events[-1]["mode"], mode)

    def test_default_trace_is_labeled_and_the_pages_load(self):
        with serve(QuietLab) as base:
            for path in ("/", "/kv-cache/", "/moe-strata/", "/tts/"):
                with request(base + path) as response:
                    self.assertIn(b"ScaDS.AI", response.read())
            data = get_json(base + "/api/moe-data")
            self.assertIn(data["trace"]["source"], ("synthetic", "recorded-routing"))
            self.assertTrue(data["trace"]["workloads"]["betrieb"])


if __name__ == "__main__":
    unittest.main()
