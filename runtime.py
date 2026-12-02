"""Shared HTTP transport and bounded, per-engine experiment queues."""

import contextlib
import json
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler


class LabError(Exception):
    pass


class Lane:
    def __init__(self, capacity=5):
        self.admission = threading.BoundedSemaphore(capacity)
        self.active = threading.Lock()

    @contextlib.contextmanager
    def enter(self, emit):
        if not self.admission.acquire(blocking=False):
            raise LabError("Warteschlange voll. Bitte gleich erneut versuchen.")
        try:
            if not self.active.acquire(blocking=False):
                emit({"kind": "status", "text": "In der Warteschlange …"})
                if not self.active.acquire(timeout=180):
                    raise LabError("Wartezeit überschritten.")
            try:
                yield
            finally:
                self.active.release()
        finally:
            self.admission.release()


def request(url, payload=None, timeout=90):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json"} if data is not None else {}
    return urllib.request.urlopen(urllib.request.Request(url, data, headers), timeout=timeout)


def get_json(url, payload=None, timeout=90):
    with request(url, payload, timeout) as response:
        return json.load(response)


def relay(url, payload, emit):
    with request(url, payload, timeout=240) as response:
        for line in response:
            if line.strip():
                emit(json.loads(line))


class Handler(BaseHTTPRequestHandler):
    def send_bytes(self, data, mime, status=200):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def send_json(self, payload, status=200):
        self.send_bytes(json.dumps(payload, ensure_ascii=False).encode(), "application/json", status)

    def read_json(self):
        if self.headers.get_content_type() != "application/json":
            raise LabError("JSON-Anfrage erwartet.")
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 4096:
                raise ValueError()
            value = json.loads(self.rfile.read(size))
        except (ValueError, UnicodeError) as error:
            raise LabError("Ungültige JSON-Anfrage.") from error
        if not isinstance(value, dict):
            raise LabError("JSON-Objekt erwartet.")
        return value

    def stream(self, action):
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()

        def emit(event):
            self.wfile.write(json.dumps(event, ensure_ascii=False).encode() + b"\n")
            self.wfile.flush()

        try:
            action(emit)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return
        except Exception as error:
            self.log_error("%s: %s", type(error).__name__, error)
            message = str(error) if isinstance(error, LabError) else (
                "Der Backend-Aufruf ist fehlgeschlagen. Details stehen im Server-Terminal."
            )
            with contextlib.suppress(OSError):
                emit({"kind": "error", "text": message})


def ms(seconds):
    return round(seconds * 1000, 1)


clock = time.perf_counter
