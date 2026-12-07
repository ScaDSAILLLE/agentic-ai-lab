"""HTTP adapters for the TriAttention runner and the Strata server."""

import json
import os
import time
import urllib.request
from urllib.error import HTTPError

from runtime import LabError, clock, ms


def _json_request(url, payload=None, headers=None, timeout=90):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request_headers = dict(headers or {})
    if data is not None:
        request_headers.setdefault("Content-Type", "application/json")
    method = "POST" if data is not None else "GET"
    request = urllib.request.Request(url, data=data, headers=request_headers, method=method)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response)


def _short(error):
    return str(error).strip().splitlines()[0][:240]


def _integer(value):
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _series(value):
    if not isinstance(value, dict):
        return {}
    result = {}
    for key in ("tokens", "kv_entries", "evictions"):
        points = value.get(key)
        if isinstance(points, list):
            result[key] = [item for item in points if isinstance(item, (int, float))]
    for key in ("source", "x_unit"):
        if isinstance(value.get(key), str):
            result[key] = value[key]
    return result


class TriAttentionBackend:
    def __init__(self, url=None, timeout=None):
        self.url = (url or os.getenv("LAB_KV_RUNNER_URL", "")).rstrip("/")
        self.expected = os.getenv("LAB_KV_EXPECTED", "qwen3").lower()
        self.timeout = int(timeout or os.getenv("LAB_KV_TIMEOUT", "900"))

    def status(self):
        label = "TriAttention · Qwen3-8B"
        if not self.url:
            return {
                "available": False,
                "label": label,
                "state": "waiting",
                "detail": "LAB_KV_RUNNER_URL ist nicht gesetzt.",
                "model": "Qwen3-8B",
            }
        try:
            value = _json_request(self.url + "/health", timeout=2)
            if not isinstance(value, dict):
                value = {}
            available = bool(value.get("ok", value.get("status") == "ok"))
            model = value.get("model", "Qwen3-8B")
            detail = value.get("detail", "Runner erreichbar." if available else "Runner meldet nicht bereit.")
            if model and self.expected not in str(model).lower():
                available = False
                detail = f"Runner meldet '{model}'; erwartet Qwen3-8B."
            return {
                "available": available,
                "label": label,
                "state": "live" if available else "waiting",
                "detail": detail,
                "model": model,
            }
        except (OSError, ValueError, json.JSONDecodeError) as error:
            return {
                "available": False,
                "label": label,
                "state": "waiting",
                "detail": "Nicht erreichbar: " + _short(error),
                "model": "Qwen3-8B",
            }

    def run(self, task, variant, emit=None):
        if not self.url:
            raise LabError("TriAttention-Runner ist nicht konfiguriert. Öffne die Aufzeichnung.", 503)
        if emit:
            emit({"kind": "status", "text": variant["label"] + " wird ausgeführt …"})
        payload = {
            "task": task,
            "variant": variant,
            "options": {"temperature": 0, "seed": 42, "prefix_reuse": False},
            "instrumentation": {"kv_unit": "entries"},
        }
        value = _json_request(self.url + "/run", payload, timeout=self.timeout)
        if not isinstance(value, dict):
            raise LabError("TriAttention-Runner liefert kein JSON-Objekt.")
        error = value.get("error")
        status = value.get("status") or ("error" if error else "complete")
        if value.get("ok") is False and status == "complete":
            status = "error"
        result = {
            "task_id": task["id"],
            "variant_id": variant["id"],
            "method": variant["method"],
            "budget_tokens": variant["budget_tokens"],
            "status": status,
            "error": error,
            "answer": value.get("answer"),
            "reference_answer": task.get("reference_answer"),
            "correct": value.get("correct"),
            "prompt_tokens": _integer(value.get("prompt_tokens")),
            "answer_tokens": _integer(value.get("answer_tokens") or value.get("generated_tokens")),
            "decode_tps": value.get("decode_tps"),
            "kv_peak": value.get("kv_peak") or value.get("occupied_entries"),
            "evictions": _integer(value.get("evictions", 0)),
            "evicted_tokens": _integer(value.get("evicted_tokens")),
            "events": value.get("events") if isinstance(value.get("events"), list) else [],
            "ttft_ms": value.get("ttft_ms"),
            "truncated": bool(value.get("truncated", status == "truncated")),
            "series": _series(value.get("series")),
            "kv_unit": value.get("kv_unit", "entries"),
            "metrics_source": value.get("metrics_source", "TriAttention-Adapter"),
            "backend": value.get("backend") if isinstance(value.get("backend"), dict) else {},
        }
        if emit:
            emit({"kind": "variant_result", "variant_id": variant["id"], "result": result})
        return result

    def source(self):
        info = self.status()
        return {
            "adapter": "triattention-http",
            "endpoint": self.url or None,
            "model": info.get("model", "Qwen3-8B"),
            "engine": os.getenv("LAB_KV_ENGINE", "TriAttention"),
            "commit": os.getenv("LAB_KV_COMMIT", "nicht gesetzt"),
            "hardware": os.getenv("LAB_KV_HARDWARE", "RTX 3090 24 GB · WSL2"),
            "software": os.getenv("LAB_KV_SOFTWARE", "PyTorch/CUDA · nicht gesetzt"),
            "notes": "Live-Lauf über den TriAttention-Runner.",
        }


class StrataBackend:
    def __init__(self, url=None, timeout=None):
        self.url = (url or os.getenv("LAB_MOE_URL", "http://127.0.0.1:8082")).rstrip("/")
        self.api_key = os.getenv("LAB_MOE_API_KEY", "")
        self.model = os.getenv("LAB_MOE_MODEL", "strata")
        self.expected = [
            value.strip().lower()
            for value in os.getenv("LAB_MOE_EXPECTED", "strata,qwen4").split(",")
            if value.strip()
        ]
        self.timeout = int(timeout or os.getenv("LAB_MOE_TIMEOUT", "300"))

    def _headers(self, json_body=False):
        headers = {}
        if self.api_key:
            headers["Authorization"] = "Bearer " + self.api_key
        if json_body:
            headers["Content-Type"] = "application/json"
        return headers

    def status(self):
        label = "Strata · Qwen4-35B-A3B"
        placement = os.getenv("LAB_MOE_PLACEMENT", "Strata Balanced · GPU 2 + Host-RAM + PLE")
        if not self.url:
            return {
                "available": False,
                "label": label,
                "state": "waiting",
                "detail": "LAB_MOE_URL ist nicht gesetzt.",
                "error_code": "strata_unreachable",
                "model": self.model,
                "placement": placement,
            }
        try:
            health = _json_request(self.url + "/health", headers=self._headers(), timeout=2)
            models = _json_request(self.url + "/v1/models", headers=self._headers(), timeout=2)
            if not isinstance(health, dict):
                health = {}
            if not isinstance(models, dict):
                models = {}
        except (OSError, ValueError, json.JSONDecodeError) as error:
            return {
                "available": False,
                "label": label,
                "state": "waiting",
                "detail": "Nicht erreichbar: " + _short(error),
                "error_code": "strata_auth" if isinstance(error, HTTPError) and error.code in (401, 403) else "strata_unreachable",
                "model": self.model,
                "placement": placement,
            }
        entries = models.get("data") if isinstance(models, dict) else None
        ids = [row["id"] for row in entries if isinstance(row, dict) and isinstance(row.get("id"), str)] if isinstance(entries, list) else []
        matching = [model_id for model_id in ids if any(token in model_id.lower() for token in self.expected)]
        model = self.model if self.model in matching else next(iter(matching), None)
        available = health.get("loaded", True) is not False
        detail = health.get("detail") or ("Modell geladen." if available else "Modell nicht geladen.")
        error_code = None if available else "strata_loading"
        if not model:
            available = False
            detail = "Backend meldet keine passende Modell-ID; erwartet Strata/Qwen4-35B-A3B."
            error_code = "strata_model" if ids or error_code is None else error_code
        return {
            "available": available,
            "label": label,
            "state": "live" if available else "waiting",
            "detail": detail,
            "model": model or self.model,
            "error_code": error_code,
            "placement": placement,
        }

    def _metrics(self):
        try:
            value = _json_request(self.url + "/metrics", headers=self._headers(), timeout=2)
            return value if isinstance(value, dict) else None
        except (OSError, ValueError, json.JSONDecodeError):
            return None

    def run(self, task, emit=None, *, messages=None):
        info = self.status()
        if not info.get("available"):
            raise LabError(info.get("detail", "Strata ist nicht erreichbar."), 503, info.get("error_code"))
        payload = {
            "model": info.get("model") or self.model,
            "messages": messages if messages is not None else [{"role": "user", "content": task["prompt"]}],
            "temperature": float(os.getenv("LAB_MOE_TEMPERATURE", "0")),
            "top_p": float(os.getenv("LAB_MOE_TOP_P", "1")),
            "max_tokens": int(task.get("max_output_tokens", 384)),
            "stream": True,
        }
        if messages is None:
            payload["stream_options"] = {"include_usage": True}
        if os.getenv("LAB_MOE_REASONING"):
            payload["reasoning_effort"] = os.environ["LAB_MOE_REASONING"]
        started = clock()
        first = None
        text = []
        thought = []
        usage = {}
        finish_reason = None
        chunks = 0

        request = urllib.request.Request(
            self.url + "/v1/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers=self._headers(json_body=True),
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            for event in self._chat_events(response):
                if event.get("error"):
                    raise LabError("Strata: " + str(event["error"])[:300], 502, "strata_rejected")
                if isinstance(event.get("usage"), dict):
                    usage.update(event["usage"])
                choices = event.get("choices") or []
                if not choices:
                    continue
                choice = choices[0]
                if choice.get("finish_reason"):
                    finish_reason = choice["finish_reason"]
                delta = choice.get("delta") or choice.get("message") or {}
                content = delta.get("content") or ""
                reasoning = delta.get("reasoning_content") or delta.get("reasoning") or ""
                if content or reasoning:
                    if first is None:
                        first = clock()
                    if content:
                        text.append(content)
                        chunks += 1
                        if messages is not None and emit:
                            emit({"kind": "text", "delta": content})
                    if reasoning:
                        thought.append(reasoning)
        total = clock() - started
        if first is None:
            raise LabError("Strata hat keinen Text geliefert.", 502, "strata_empty")
        completion_tokens = usage.get("completion_tokens")
        if isinstance(completion_tokens, int):
            token_source = "usage"
        else:
            completion_tokens = chunks or None
            token_source = "stream-chunks"
        ttft_seconds = first - started
        decode_tps = (
            round((completion_tokens - 1) / (total - ttft_seconds), 2)
            if completion_tokens and completion_tokens > 1 and total > ttft_seconds + 0.001
            else None
        )
        answer = "".join(text).strip()
        if messages is not None:
            if not answer:
                raise LabError("Das Modell hat keine sichtbare Antwort geliefert.", 502,
                               "strata_reasoning_only" if thought else "strata_empty")
            return {"status": "truncated" if finish_reason == "length" else "complete",
                    "answer": answer, "decode_tps": decode_tps if token_source == "usage" else None}
        answer = answer or "".join(thought).strip()
        metrics = self._metrics()
        result = {
            "task_id": task["id"],
            "placement_id": "strata-live",
            "label": "Strata live",
            "backend": "Strata",
            "model": info["model"],
            "status": "truncated" if finish_reason == "length" else "complete",
            "finish_reason": finish_reason,
            "ttft_ms": ms(ttft_seconds),
            "elapsed_ms": ms(total),
            "decode_tps": decode_tps,
            "decode_tps_source": token_source,
            "prompt_tokens": usage.get("prompt_tokens"),
            "answer_tokens": completion_tokens,
            "answer": answer,
            "reasoning": "".join(thought).strip() or None,
            "reference_answer": task.get("reference"),
            "evaluation": task.get("evaluation"),
            "metrics_source": "Strata /metrics" if metrics else "Backend nicht geliefert",
            "backend_metrics": metrics,
            "source": "live",
            "measured_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        }
        if emit:
            emit({"kind": "result", "result": result})
        return result

    @staticmethod
    def _chat_events(response):
        if response.headers.get_content_type() == "application/json":
            event = json.load(response)
            if isinstance(event, dict):
                yield event
            return
        for raw in response:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                event = json.loads(data)
            except json.JSONDecodeError:
                continue
            if isinstance(event, dict):
                yield event

    def source(self):
        info = self.status()
        return {
            "adapter": "strata-openai",
            "endpoint": self.url,
            "model": info.get("model") or self.model,
            "placement": info.get("placement"),
            "engine": os.getenv("LAB_MOE_ENGINE", "strata-q4-lite 0.1.74"),
            "hardware": os.getenv("LAB_MOE_HARDWARE", "RTX 3090 24 GB · Windows 11"),
            "context": os.getenv("LAB_MOE_CONTEXT", "8192"),
            "notes": "Live-Messung der vorbereiteten Strata-Konfiguration.",
        }

