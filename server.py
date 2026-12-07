"""One LAN entry point for the workshop stations."""

import argparse
import json
import os
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

from backends import StrataBackend, TriAttentionBackend
from runstore import RunStore, now_iso
from runtime import Handler, LabError, Lane, get_json, relay
from workshop_tasks import KV_TASKS, KV_VARIANTS, MOE_STUDY_TASK, MOE_TASK, task_by_id

ROOT = Path(__file__).resolve().parent
RUNS = Path(os.getenv("LAB_RUNS_ROOT", str(ROOT / "runs"))).resolve()
APPS = ("kv-cache", "moe-strata", "tts")
MIME_TYPES = {".html": "text/html", ".js": "text/javascript", ".css": "text/css"}
TTS_ENDPOINTS = {
    "sopro": os.getenv("LAB_SOPRO_URL", "http://127.0.0.1:8091").rstrip("/"),
    "omnivoice": os.getenv("LAB_OMNI_URL", "http://127.0.0.1:8092").rstrip("/"),
}
KV_BACKEND = TriAttentionBackend()
MOE_BACKEND = StrataBackend()
KV_STORE = RunStore(RUNS / "kv", ROOT / "fixtures" / "kv")
MOE_STORE = RunStore(RUNS / "moe", ROOT / "fixtures" / "moe")
LANES = {"kv": Lane(capacity=4), "moe": Lane(capacity=4)}

STATIC = {"/": ROOT / "web/index.html"}
for app in APPS:
    folder = ROOT / "apps" / app
    STATIC[f"/{app}/"] = folder / "index.html"
    for asset in folder.glob("*.js"):
        STATIC[f"/{app}/{asset.name}"] = asset
for asset in (ROOT / "web").glob("*"):
    if asset.suffix in {".js", ".css"}:
        STATIC[f"/assets/{asset.name}"] = asset


def tts_status(name, url):
    try:
        value = get_json(url + "/health", timeout=1.5)
        ok = value.get("status") == "ok"
        return {
            "ok": ok,
            "mode": "live" if ok else "waiting",
            "label": "Sopro" if name == "sopro" else "OmniVoice",
            "detail": "Worker bereit." if ok else "Worker meldet nicht bereit.",
        }
    except (OSError, ValueError):
        return {
            "ok": False,
            "mode": "waiting",
            "label": "Sopro" if name == "sopro" else "OmniVoice",
            "detail": "Nicht erreichbar.",
        }


def station_status(name):
    if name == "kv":
        backend = KV_BACKEND.status()
        recording = KV_STORE.latest_measurement()
        preview = KV_STORE.latest_preview()
        mode = "live" if backend["available"] else ("recording" if recording else "waiting")
        return {
            **backend,
            "ok": backend["available"],
            "mode": mode,
            "recording": KV_STORE.summary(recording),
            "preview": KV_STORE.summary(preview),
            "queue": LANES["kv"].snapshot(),
        }
    if name == "moe":
        backend = MOE_BACKEND.status()
        recording = MOE_STORE.latest_measurement()
        preview = MOE_STORE.latest_preview()
        mode = "live" if backend["available"] else ("recording" if recording else "waiting")
        return {
            **backend,
            "ok": backend["available"],
            "mode": mode,
            "recording": MOE_STORE.summary(recording),
            "preview": MOE_STORE.summary(preview),
            "queue": LANES["moe"].snapshot(),
        }
    return tts_status(name, TTS_ENDPOINTS[name])


def kv_data(task_id=None):
    return {
        "station": "kv",
        "live": KV_BACKEND.status(),
        "recording": KV_STORE.latest_measurement(task_id),
        "preview": KV_STORE.latest_preview(),
        "tasks": list(KV_TASKS),
        "variants": list(KV_VARIANTS),
        "queue": LANES["kv"].snapshot(),
    }


def moe_data(include_reference=False):
    data = {
        "station": "moe",
        "live": MOE_BACKEND.status(),
        "recording": MOE_STORE.latest_measurement(),
        "preview": MOE_STORE.latest_preview(),
        "tasks": [MOE_TASK, MOE_STUDY_TASK] if include_reference else [MOE_TASK],
        "queue": LANES["moe"].snapshot(),
    }
    if include_reference:
        data["reference"] = MOE_STORE.latest_measurement(matches=is_moe_reference)
    return data


def is_moe_reference(run):
    # Keep a complete A/B package available even after a new standalone run.
    for result in run["results"].values():
        rows = result.get("placements", []) if isinstance(result, dict) else []
        ids = {row.get("placement_id") for row in rows if isinstance(row, dict)}
        if "gpu-only" in ids and ids.intersection({"strata-gguf", "strata-live"}):
            return True
    return False


def chat_messages(body):
    messages = body.get("messages")
    if not isinstance(messages, list) or not 1 <= len(messages) <= 7 or len(messages) % 2 == 0:
        raise LabError("Eine Textnachricht mit optionalem Chatverlauf wird erwartet.")
    clean = []
    for index, item in enumerate(messages):
        role = "assistant" if index % 2 else "user"
        text = item.get("content") if isinstance(item, dict) else None
        if not isinstance(text, str) or not text.strip() or item.get("role") != role or (role == "user" and len(text.strip()) > 800):
            raise LabError("Nur Chattext wird unterstützt (max. 800 Zeichen je Benutzernachricht).")
        clean.append({"role": role, "content": text.strip()})
    return clean


def note(emit, logs, event):
    logs.append(json.dumps(event, ensure_ascii=False))
    emit(event)


def execute_kv(task, emit):
    logs = []
    results = {task["id"]: {}}
    series = {task["id"]: {}}
    for variant in KV_VARIANTS:
        note(emit, logs, {"kind": "variant_start", "variant_id": variant["id"], "label": variant["label"]})
        result = KV_BACKEND.run(task, variant, lambda event: note(emit, logs, event))
        series[task["id"]][variant["id"]] = result.pop("series", {})
        results[task["id"]][variant["id"]] = result
    manifest = {
        "schema": "lab.kv.run.v1",
        "run_id": now_iso().replace(":", "").replace("+", "-"),
        "title": f"TriAttention · {task['label']}",
        "kind": "measurement",
        "origin": "live",
        "mode": "live",
        "parallelism": 1,
        "reference_eligible": all(
            item.get("status") == "complete" for item in results[task["id"]].values()
        ),
        "created_at": now_iso(),
        "source": KV_BACKEND.source(),
        "instrumentation": {
            "kv_unit": "entries",
            "budget_includes_prompt": True,
            "prefix_reuse": False,
            "sampling": {"temperature": 0, "seed": 42},
        },
        "tasks": [task],
        "variants": list(KV_VARIANTS),
    }
    return KV_STORE.save(manifest, results, series, "\n".join(logs))


def execute_moe(task, emit):
    logs = []
    note(emit, logs, {"kind": "status", "text": "Strata-Lauf startet …"})
    result = MOE_BACKEND.run(task, lambda event: note(emit, logs, event))
    manifest = {
        "schema": "lab.moe.run.v1",
        "run_id": now_iso().replace(":", "").replace("+", "-"),
        "title": f"Strata · {task['label']}",
        "kind": "measurement",
        "origin": "live",
        "mode": "live",
        "parallelism": 1,
        "reference_eligible": result.get("status") == "complete",
        "created_at": now_iso(),
        "source": MOE_BACKEND.source(),
        "instrumentation": {
            "gpu_source": "Strata /metrics",
            "host_source": "Strata /metrics",
            "comparison_rule": "Durchsatz nur bei erfolgreichem Lauf; sonst leer.",
        },
        "tasks": [task],
        "placements": [{"id": result["placement_id"], "label": result["label"]}],
    }
    results = {task["id"]: {"placements": [result]}}
    return MOE_STORE.save(manifest, results, None, "\n".join(logs))


class LabHandler(Handler):
    def do_GET(self):
        route = urlsplit(self.path).path
        if route == "/api/status":
            jobs = {"kv": "kv", "moe": "moe", "sopro": "sopro", "omnivoice": "omnivoice"}
            with ThreadPoolExecutor(max_workers=4) as pool:
                status = dict(zip(jobs, pool.map(station_status, jobs.values())))
            self.send_json(status)
            return
        if route == "/api/kv/data":
            task_id = (parse_qs(urlsplit(self.path).query).get("task_id") or [None])[0]
            self.send_json(kv_data(task_id))
            return
        if route == "/api/moe/data":
            query = parse_qs(urlsplit(self.path).query)
            self.send_json(moe_data(include_reference=query.get("workshop") == ["1"]))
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
                task = task_by_id("kv", body.get("task_id"))
                if not task:
                    raise LabError("Bitte eine vorbereitete Aufgabe auswählen.")
                if not KV_BACKEND.status()["available"]:
                    raise LabError("TriAttention ist nicht verfügbar. Öffne die Aufzeichnung.", 503)

                def action(emit):
                    with LANES["kv"].enter(emit) as slot:
                        emit({"kind": "started", "queue": slot, "task_id": task["id"]})
                        run = execute_kv(task, emit)
                        emit({"kind": "run", "run": run})

                self.stream(action)
            elif route == "/api/moe/chat":
                messages = chat_messages(body)

                def action(emit):
                    with LANES["moe"].enter(emit):
                        emit({"kind": "started"})
                        try:
                            result = MOE_BACKEND.run({"max_output_tokens": 384}, emit, messages=messages)
                        except HTTPError as error:
                            self.log_error("Strata chat: HTTP %s", error.code)
                            error.close()
                            code = "strata_auth" if error.code in (401, 403) else "strata_rejected"
                            emit({"kind": "error", "code": code, "text": "Strata hat die Anfrage abgelehnt."})
                            return
                        except LabError as error:
                            code = error.code or "strata_rejected"
                            self.log_error("Strata chat: %s", code)
                            emit({"kind": "error", "code": code, "text": "Strata hat keine Antwort geliefert."})
                            return
                        except (OSError, ValueError) as error:
                            if isinstance(error, (BrokenPipeError, ConnectionResetError, ConnectionAbortedError)):
                                raise
                            self.log_error("Strata chat: %s", type(error).__name__)
                            emit({"kind": "error", "code": "strata_unreachable", "text": "Strata antwortet nicht."})
                            return
                        emit({"kind": "result", **result})

                self.stream(action)
            elif route == "/api/moe":
                task = task_by_id("moe", body.get("task_id"))
                if not task:
                    raise LabError("Bitte die vorbereitete Testanfrage auswählen.")
                if not MOE_BACKEND.status()["available"]:
                    raise LabError("Strata ist nicht verfügbar. Öffne die Aufzeichnung.", 503)

                def action(emit):
                    with LANES["moe"].enter(emit) as slot:
                        emit({"kind": "started", "queue": slot, "task_id": task["id"]})
                        run = execute_moe(task, emit)
                        emit({"kind": "run", "run": run})

                self.stream(action)
            elif route in ("/api/tts/sopro", "/api/tts/omnivoice"):
                backend = route.rsplit("/", 1)[-1]
                spoken = body.get("text", "")
                mode = body.get("mode", "batch")
                if not isinstance(spoken, str) or not 1 <= len(spoken.strip()) <= 500:
                    raise LabError("Bitte 1 bis 500 Zeichen eingeben.")
                if mode not in ("stream", "batch") or (backend == "omnivoice" and mode != "batch"):
                    raise LabError("Dieser Audiomodus ist für das Backend nicht verfügbar.")
                self.stream(lambda emit: relay(TTS_ENDPOINTS[backend] + "/synthesize", {
                    "text": spoken.strip(), "mode": mode,
                }, emit))
            else:
                self.send_error(404)
        except LabError as error:
            self.send_json({"error": str(error)}, error.status)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    print(f"Workshop: http://{args.host}:{args.port}/", flush=True)
    with ThreadingHTTPServer((args.host, args.port), LabHandler) as server:
        server.serve_forever()
