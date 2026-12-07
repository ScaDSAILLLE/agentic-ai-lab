"""Small HTTP client for the existing lab gateway.

Only fixed gateway routes and fixed workshop payloads are used here. The
browser never talks to the GPU services directly; it only sees Gradio.
"""

from __future__ import annotations

import contextlib
import json
import threading
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

from config import GATEWAY_TOKEN, GATEWAY_URL


class GatewayError(RuntimeError):
    """A gateway request failed in a way the participant should see."""

    def __init__(self, message: str, *, status: int | None = None, code: str | None = None):
        super().__init__(message)
        self.status = status
        self.code = code


class JobStopped(GatewayError):
    """The current Gradio job was stopped by the participant."""


@dataclass
class Job:
    session: str
    stopped: threading.Event = field(default_factory=threading.Event)
    _responses: list[Any] = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock)
    _closed: bool = False

    def add_response(self, response: Any) -> None:
        with self._lock:
            self._responses.append(response)
            if self._closed:
                self._close_responses_locked()

    def remove_response(self, response: Any) -> None:
        with self._lock:
            if response in self._responses:
                self._responses.remove(response)

    def check(self) -> None:
        if self.stopped.is_set():
            raise JobStopped("Der Lauf wurde gestoppt.")

    def stop(self) -> None:
        self.stopped.set()
        with self._lock:
            self._closed = True
            self._close_responses_locked()

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._close_responses_locked()

    def _close_responses_locked(self) -> None:
        for response in self._responses:
            with contextlib.suppress(OSError):
                response.close()
        self._responses.clear()


class JobRegistry:
    """One live Gradio job per participant session."""

    def __init__(self) -> None:
        self._active: dict[str, Job] = {}
        self._lock = threading.Lock()

    def begin(self, session: str) -> Job:
        job = Job(session=session)
        with self._lock:
            previous = self._active.get(session)
            if previous is not None:
                previous.stop()
            self._active[session] = job
        return job

    def stop(self, session: str) -> bool:
        with self._lock:
            job = self._active.get(session)
            if job is None:
                return False
            job.stop()
            return True

    def end(self, job: Job) -> None:
        with self._lock:
            if self._active.get(job.session) is job:
                del self._active[job.session]
        job.close()


class Gateway:
    def __init__(
        self,
        base_url: str = GATEWAY_URL,
        token: str = GATEWAY_TOKEN,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.token = token.strip()

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        return headers

    def _request(self, path: str, payload: dict | None, timeout: int) -> urllib.request.Request:
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        headers = self._headers()
        if data is not None:
            headers["Content-Type"] = "application/json"
        return urllib.request.Request(
            self.base_url + path,
            data=data,
            headers=headers,
            method="POST" if data is not None else "GET",
        )

    @staticmethod
    def _error_text(error: urllib.error.HTTPError) -> str:
        try:
            body = error.read().decode("utf-8", "replace")
            value = json.loads(body)
            if isinstance(value, dict) and value.get("error"):
                return str(value["error"])
        except (OSError, ValueError, json.JSONDecodeError):
            pass
        return f"Gateway antwortet mit HTTP {error.code}."

    def get_json(self, path: str, timeout: int = 30) -> dict:
        try:
            with urllib.request.urlopen(
                self._request(path, None, timeout), timeout=timeout
            ) as response:
                value = json.load(response)
        except urllib.error.HTTPError as error:
            raise GatewayError(self._error_text(error), status=error.code) from error
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise GatewayError(
                "Gateway nicht erreichbar. Läuft der Lab-Server unter "
                f"{self.base_url}?"
            ) from error
        except (ValueError, json.JSONDecodeError) as error:
            raise GatewayError("Gateway liefert keine gültige JSON-Antwort.") from error
        if not isinstance(value, dict):
            raise GatewayError("Gateway liefert kein JSON-Objekt.")
        return value

    def status(self) -> dict:
        return self.get_json("/api/status", timeout=15)

    def kv_data(self, task_id: str | None = None) -> dict:
        path = "/api/kv/data"
        if task_id:
            path += "?task_id=" + urllib.parse.quote(str(task_id), safe="")
        return self.get_json(path, timeout=30)

    def moe_data(self) -> dict:
        return self.get_json("/api/moe/data?workshop=1", timeout=30)

    def stream(
        self,
        path: str,
        payload: dict,
        job: Job,
        timeout: int,
    ) -> Iterator[dict]:
        """Yield NDJSON events from a gateway POST route."""
        job.check()
        try:
            response = urllib.request.urlopen(
                self._request(path, payload, timeout), timeout=timeout
            )
        except urllib.error.HTTPError as error:
            raise GatewayError(self._error_text(error), status=error.code) from error
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise GatewayError(
                "Gateway nicht erreichbar. Läuft der Lab-Server unter "
                f"{self.base_url}?", code="gateway_unreachable",
            ) from error

        job.add_response(response)
        try:
            with response:
                for raw in response:
                    job.check()
                    line = raw.decode("utf-8", "replace").strip()
                    if not line:
                        continue
                    try:
                        event = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(event, dict):
                        continue
                    if event.get("kind") == "error":
                        raise GatewayError(str(event.get("text", "Lauf fehlgeschlagen.")), code=event.get("code"))
                    yield event
        except JobStopped:
            raise
        except (ValueError, OSError) as error:
            if job.stopped.is_set():
                raise JobStopped("Der Lauf wurde gestoppt.") from error
            raise GatewayError(f"Der Messstrom wurde unterbrochen: {error}") from error
        finally:
            job.remove_response(response)
