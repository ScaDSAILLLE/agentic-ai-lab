"""One LAN entry point. Inference services listen on loopback or a configured host."""

import argparse
import json
import os
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from inference import MOE_PROMPTS, kv_pair, moe_run
from runtime import Handler, LabError, Lane, get_json, relay

ROOT = Path(__file__).resolve().parent
APPS = ("kv-cache", "moe-strata", "tts")
MIME_TYPES = {".html": "text/html", ".js": "text/javascript", ".css": "text/css"}
ENDPOINTS = {
    "kv": os.getenv("LAB_KV_URL", "http://127.0.0.1:8081").rstrip("/"),
    "moe": os.getenv("LAB_MOE_URL", "http://127.0.0.1:8082").rstrip("/"),
    "sopro": os.getenv("LAB_SOPRO_URL", "http://127.0.0.1:8091").rstrip("/"),
    "omnivoice": os.getenv("LAB_OMNI_URL", "http://127.0.0.1:8092").rstrip("/"),
}
LANES = {name: Lane() for name in ("kv", "moe")}
LIVE_MODES = {"gpu": "A · GPU", "ram": "B · RAM", "cache": "C · Expert-Cache"}


def optional_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return default


def use_live(name, operation):
    def run(emit):
        with LANES[name].enter(emit):
            operation(emit)
    return run


def health(name, url):
    try:
        value = get_json(url + "/health", timeout=1.5)
        return name, value.get("status") == "ok"
    except (OSError, ValueError):
        return name, False


STATIC = {"/": ROOT / "web/index.html"}
for app in APPS:
    folder = ROOT / "apps" / app
    STATIC[f"/{app}/"] = folder / "index.html"
    for asset in folder.glob("*.js"):
        STATIC[f"/{app}/{asset.name}"] = asset
for asset in (ROOT / "web").glob("*"):
    if asset.suffix in {".js", ".css"}:
        STATIC[f"/assets/{asset.name}"] = asset


class LabHandler(Handler):
    def do_GET(self):
        route = urlsplit(self.path).path
        if route == "/api/status":
            with ThreadPoolExecutor(max_workers=4) as pool:
                status = dict(pool.map(lambda item: health(*item), ENDPOINTS.items()))
            self.send_json(status)
            return
        if route == "/api/moe-data":
            folder = ROOT / "apps/moe-strata"
            mode = os.getenv("LAB_MOE_MODE", "cache")
            self.send_json({
                "live_mode": LIVE_MODES.get(mode, "Konfiguration am Host prüfen"),
                "benchmark": optional_json(folder / "benchmark.local.json", []),
                "trace": optional_json(folder / "trace.local.json", optional_json(folder / "trace-example.json", {})),
            })
            return
        if route in {f"/{app}" for app in APPS}:
            self.send_response(308)
            self.send_header("Location", route + "/")
            self.end_headers()
            return
        if route not in STATIC:
            self.send_error(404)
            return
        path = STATIC[route]
        self.send_bytes(path.read_bytes(), MIME_TYPES[path.suffix] + "; charset=utf-8")

    def do_POST(self):
        route = urlsplit(self.path).path
        try:
            body = self.read_json()
            if route == "/api/kv":
                length = body.get("length")
                placement = body.get("placement")
                order = body.get("order")
                if (
                    type(length) is not int or length not in (4096, 8192, 12000)
                    or placement not in ("early", "late") or order not in ("cold-first", "warm-first")
                ):
                    raise LabError("Bitte Kontext, Position und Reihenfolge auswählen.")
                self.stream(use_live("kv", lambda emit: emit(kv_pair(ENDPOINTS["kv"], length, placement, order, emit))))
            elif route == "/api/moe":
                scenario = body.get("scenario")
                if scenario not in tuple(MOE_PROMPTS):
                    raise LabError("Bitte eine der beiden Aufgaben auswählen.")
                self.stream(use_live("moe", lambda emit: emit({
                    "kind": "result", "source": "live", "scenario": scenario,
                    **moe_run(ENDPOINTS["moe"], scenario, emit),
                })))
            elif route in ("/api/tts/sopro", "/api/tts/omnivoice"):
                backend = route.rsplit("/", 1)[-1]
                spoken = body.get("text", "")
                mode = body.get("mode", "batch")
                if not isinstance(spoken, str) or not 1 <= len(spoken.strip()) <= 500:
                    raise LabError("Bitte 1 bis 500 Zeichen eingeben.")
                if mode not in ("stream", "batch") or (backend == "omnivoice" and mode != "batch"):
                    raise LabError("Dieser Audiomodus ist für das Backend nicht verfügbar.")
                self.stream(lambda emit: relay(ENDPOINTS[backend] + "/synthesize", {
                    "text": spoken.strip(), "mode": mode,
                }, emit))
            else:
                self.send_error(404)
        except LabError as error:
            self.send_json({"error": str(error)}, 400)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    print(f"Workshop: http://{args.host}:{args.port}/", flush=True)
    with ThreadingHTTPServer((args.host, args.port), LabHandler) as server:
        server.serve_forever()
