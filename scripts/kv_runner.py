#!/usr/bin/env python3
"""Local TriAttention runner for the KV-cache station."""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "runs"
LOGS = ROOT / "logs" / "triattention"
MODEL = Path(os.getenv("LAB_KV_MODEL", "/home/livinglab/models/qwen3-8b"))
STATS = Path(os.getenv("LAB_KV_STATS", "/home/livinglab/tools/triattention/triattention/calibration/for_aime25_experiment/qwen3_8b.pt"))
TRIATTN_ROOT = Path(os.getenv("LAB_TRIATTN_ROOT", "/home/livinglab/tools/triattention"))
BOOTSTRAP_DIR = Path(os.getenv("LAB_TRIATTN_BOOTSTRAP", str(ROOT / "scripts" / "triattention_bootstrap")))
VLLM_PYTHON = Path(os.getenv("LAB_TRIATTN_PYTHON", "/home/livinglab/venvs/tri/bin/python"))
VLLM_PORT = int(os.getenv("LAB_TRIATTN_VLLM_PORT", "8101"))
VLLM_VERSION = os.getenv("LAB_VLLM_VERSION", "0.18.0")
TRIATTN_COMMIT = os.getenv("LAB_TRIATTN_COMMIT", "ee5e2f853489fa8139ec3ad75e4f1ef2e11e6ce8")
CC = os.getenv("LAB_TRIATTN_CC", "/home/livinglab/tools/zig-cc")
TRITON_CACHE = os.getenv("LAB_TRITON_CACHE", "/home/livinglab/.cache/triton")
GPU = os.getenv("LAB_KV_GPU", "0")
REQUEST_TIMEOUT = int(os.getenv("LAB_KV_REQUEST_TIMEOUT", "900"))
LOCK = threading.Lock()
CHILD = None


class RunnerError(RuntimeError):
    pass


def _port_free(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex(("127.0.0.1", port)) != 0


def _tail(path, count=30):
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    return "\n".join(lines[-count:])


def _vllm_env(variant, events_path):
    env = os.environ.copy()
    env.update({
        "CUDA_VISIBLE_DEVICES": GPU,
        "CC": CC,
        "TRITON_CACHE_DIR": TRITON_CACHE,
        "VLLM_LOGGING_LEVEL": "INFO",
        "VLLM_PLUGINS": "triattention",
        "PYTHONPATH": str(BOOTSTRAP_DIR),
        "TRIATTN_AUTOLOAD": "1",
        "LAB_TRIATTN_EVENTS_LOG": str(events_path),
        "LAB_VLLM_VERSION": VLLM_VERSION,
        "LAB_TRIATTN_COMMIT": TRIATTN_COMMIT,
        "HF_HUB_OFFLINE": "1",
    })
    if variant.get("method") == "fullkv":
        env["ENABLE_TRIATTENTION"] = "0"
        env.pop("LAB_TRIATTN_EVENTS_LOG", None)
        for key in list(env):
            if key.startswith("TRIATTN_RUNTIME_"):
                env.pop(key, None)
    else:
        env.update({
            "ENABLE_TRIATTENTION": "1",
            "TRIATTN_RUNTIME_KV_BUDGET": str(int(variant["budget_tokens"])),
            "TRIATTN_RUNTIME_SPARSE_STATS_PATH": str(STATS),
            "TRIATTN_RUNTIME_LOG_DECISIONS": "1",
            "TRIATTN_RUNTIME_REQUIRE_TRITON_SCORING": "1",
            "TRIATTN_RUNTIME_ENABLE_EXPERIMENTAL_KV_COMPACTION": "true",
            "TRIATTN_RUNTIME_ENABLE_EXPERIMENTAL_BLOCK_RECLAIM": "true",
            "TRIATTN_RUNTIME_INCLUDE_PREFILL_IN_BUDGET": "true",
            "TRIATTN_RUNTIME_PROTECT_PREFILL": "false",
            "TRIATTN_RUNTIME_DIVIDE_LENGTH": "128",
            "TRIATTN_RUNTIME_WINDOW_SIZE": "128",
        })
    return env


def _start_vllm(variant, log_path, events_path):
    global CHILD
    if not _port_free(VLLM_PORT):
        raise RunnerError(f"Port {VLLM_PORT} ist belegt.")
    log = log_path.open("w", encoding="utf-8")
    cmd = [
        str(VLLM_PYTHON), "-m", "vllm.entrypoints.openai.api_server",
        "--model", str(MODEL),
        "--served-model-name", "Qwen3-8B",
        "--dtype", "bfloat16",
        "--max-model-len", "16384",
        "--max-num-seqs", "1",
        "--max-num-batched-tokens", "1024",
        "--enforce-eager",
        "--no-async-scheduling",
        "--no-enable-prefix-caching",
        "--gpu-memory-utilization", "0.82",
        "--trust-remote-code",
        "--host", "127.0.0.1",
        "--port", str(VLLM_PORT),
    ]
    proc = subprocess.Popen(
        cmd,
        cwd=str(TRIATTN_ROOT),
        env=_vllm_env(variant, events_path),
        stdout=log,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        start_new_session=True,
    )
    CHILD = proc
    started = time.monotonic()
    try:
        for _ in range(240):
            if proc.poll() is not None:
                raise RunnerError("vLLM ist beim Start beendet:\n" + _tail(log_path))
            if _http_ok(f"http://127.0.0.1:{VLLM_PORT}/health", timeout=1):
                return proc, log, started
            time.sleep(1)
        raise RunnerError("vLLM wurde nicht rechtzeitig bereit.")
    except Exception:
        _stop_process(proc)
        CHILD = None
        log.close()
        raise


def _stop_process(proc):
    if proc is None or proc.poll() is not None:
        return
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        proc.wait(timeout=15)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.wait(timeout=10)


def _http_ok(url, timeout=2):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            return 200 <= response.status < 300
    except (OSError, urllib.error.URLError):
        return False


def _post_stream(url, body, timeout):
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    content = []
    usage = {}
    finish_reason = None
    first_at = None
    last_at = None
    started = time.monotonic()
    with urllib.request.urlopen(request, timeout=timeout) as response:
        for raw in response:
            line = raw.decode("utf-8", errors="replace").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                payload = json.loads(data)
            except json.JSONDecodeError:
                continue
            if payload.get("usage"):
                usage = payload["usage"]
            for choice in payload.get("choices") or []:
                finish_reason = choice.get("finish_reason") or finish_reason
                delta = (choice.get("delta") or {}).get("content")
                if delta:
                    now = time.monotonic()
                    first_at = first_at or now
                    last_at = now
                    content.append(delta)
    elapsed = time.monotonic() - started
    text = "".join(content)
    prompt_tokens = int((usage or {}).get("prompt_tokens") or 0)
    answer_tokens = int((usage or {}).get("completion_tokens") or 0)
    decode_tps = None
    if answer_tokens > 1 and first_at is not None and last_at is not None and last_at > first_at:
        decode_tps = round((answer_tokens - 1) / (last_at - first_at), 2)
    elif answer_tokens and elapsed > 0:
        decode_tps = round(answer_tokens / elapsed, 2)
    ttft_ms = round((first_at - started) * 1000, 1) if first_at is not None else None
    return {
        "answer": text,
        "answer_tokens": answer_tokens,
        "prompt_tokens": prompt_tokens,
        "finish_reason": finish_reason,
        "decode_tps": decode_tps,
        "ttft_ms": ttft_ms,
        "wall_seconds": round(elapsed, 2),
    }


def _warmup():
    body = {
        "model": "Qwen3-8B",
        "messages": [{"role": "user", "content": "Antworte nur mit OK."}],
        "temperature": 0,
        "max_tokens": 4,
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    try:
        _post_stream(f"http://127.0.0.1:{VLLM_PORT}/v1/chat/completions", body, timeout=300)
    except Exception:
        pass


def _parse_events(path, prompt_tokens):
    events = []
    if not path.exists():
        return events
    prefill_steps = max(1, math.ceil(max(1, prompt_tokens) / 1024))
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            item = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if item.get("status") != "applied":
            continue
        details = item.get("details") or {}
        before = details.get("effective_tokens_before")
        if not isinstance(before, int):
            before = None
        after = item.get("cache_len_after")
        if not isinstance(after, int):
            after = details.get("cache_len_after")
        if not isinstance(after, int):
            continue
        step = int(item.get("step") or 0)
        token = max(0, step - prefill_steps)
        removed = max(0, before - after) if isinstance(before, int) else 0
        events.append({
            "step": step,
            "token": token,
            "before": before,
            "after": after,
            "removed": removed,
            "reclaimed_blocks": details.get("reclaimed_block_count"),
            "reason": item.get("reason"),
        })
    events.sort(key=lambda value: (value["token"], value["step"]))
    return events


def _series_for_full(prompt_tokens, answer_tokens):
    return {
        "tokens": [0, answer_tokens],
        "kv_entries": [prompt_tokens, prompt_tokens + answer_tokens],
        "evictions": [],
        "source": "vLLM token usage",
        "x_unit": "generated_tokens",
    }


def _series_for_events(events, prompt_tokens, answer_tokens):
    tokens = [0]
    entries = [prompt_tokens]
    evictions = []
    last_x = 0
    for event in events:
        x = min(answer_tokens, max(0, int(event["token"])))
        if event.get("before") is not None:
            tokens.append(x)
            entries.append(int(event["before"]))
        tokens.append(x)
        entries.append(int(event["after"]))
        evictions.append(x)
        last_x = x
    end_value = entries[-1] + max(0, answer_tokens - last_x)
    if answer_tokens > last_x:
        tokens.append(answer_tokens)
        entries.append(end_value)
    elif not events:
        tokens.append(answer_tokens)
        entries.append(prompt_tokens + answer_tokens)
    return {
        "tokens": tokens,
        "kv_entries": entries,
        "evictions": evictions,
        "source": "TriAttention compression events; token position derived from scheduler step",
        "x_unit": "generated_tokens_estimate",
    }


def _correct(answer, reference):
    if not reference:
        return None
    match = re.search(r"Antwort\s*:\s*\$?(-?\d+)", answer or "", flags=re.IGNORECASE)
    if not match:
        return False
    return match.group(1).lstrip("0") == str(reference).lstrip("0")


def _run_variant(task, variant):
    LOGS.mkdir(parents=True, exist_ok=True)
    events_path = Path(tempfile.mktemp(prefix="triattention-events-", suffix=".jsonl", dir="/tmp"))
    stamp = time.strftime("%Y%m%dT%H%M%S")
    log_path = LOGS / f"{stamp}-{variant['id']}.log"
    proc = None
    log = None
    try:
        proc, log, started = _start_vllm(variant, log_path, events_path)
        _warmup()
        request_body = {
            "model": "Qwen3-8B",
            "messages": [{"role": "user", "content": task["prompt"]}],
            "temperature": 0,
            "seed": 42,
            "max_tokens": int(task.get("max_output_tokens") or 4096),
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        measured = _post_stream(
            f"http://127.0.0.1:{VLLM_PORT}/v1/chat/completions",
            request_body,
            timeout=REQUEST_TIMEOUT,
        )
        events = _parse_events(events_path, measured["prompt_tokens"])
        if variant.get("method") == "fullkv":
            series = _series_for_full(measured["prompt_tokens"], measured["answer_tokens"])
            kv_peak = measured["prompt_tokens"] + measured["answer_tokens"]
        else:
            series = _series_for_events(events, measured["prompt_tokens"], measured["answer_tokens"])
            kv_peak = max(series["kv_entries"]) if series["kv_entries"] else None
        status = "truncated" if measured["finish_reason"] == "length" else "complete"
        result = {
            "task_id": task["id"],
            "variant_id": variant["id"],
            "method": variant["method"],
            "budget_tokens": variant.get("budget_tokens"),
            "status": status,
            "error": None,
            "answer": measured["answer"],
            "reference_answer": task.get("reference_answer"),
            "correct": _correct(measured["answer"], task.get("reference_answer")),
            "prompt_tokens": measured["prompt_tokens"],
            "answer_tokens": measured["answer_tokens"],
            "decode_tps": measured["decode_tps"],
            "ttft_ms": measured["ttft_ms"],
            "wall_seconds": measured["wall_seconds"],
            "startup_seconds": round(time.monotonic() - started - measured["wall_seconds"], 2),
            "kv_peak": kv_peak,
            "evictions": len(events),
            "evicted_tokens": sum(event["removed"] for event in events),
            "events": events,
            "truncated": status == "truncated",
            "series": series,
            "kv_unit": "entries",
            "metrics_source": "vLLM 0.18.0 + TriAttention compression event log",
            "backend": {
                "engine": f"vLLM {VLLM_VERSION}",
                "triattention_commit": TRIATTN_COMMIT,
                "model": str(MODEL),
                "stats": str(STATS),
                "gpu": GPU,
                "budget_includes_prompt": True,
                "prefix_reuse": False,
                "vllm_log": str(log_path),
            },
        }
        return result
    except Exception as exc:
        return {
            "task_id": task.get("id"),
            "variant_id": variant.get("id"),
            "method": variant.get("method"),
            "budget_tokens": variant.get("budget_tokens"),
            "status": "error",
            "error": f"{type(exc).__name__}: {exc}",
            "answer": None,
            "reference_answer": task.get("reference_answer"),
            "correct": None,
            "prompt_tokens": None,
            "answer_tokens": None,
            "decode_tps": None,
            "kv_peak": None,
            "evictions": 0,
            "events": [],
            "series": {"tokens": [], "kv_entries": [], "evictions": []},
            "kv_unit": "entries",
            "metrics_source": "vLLM 0.18.0 + TriAttention",
            "backend": {"vllm_log": str(log_path)},
        }
    finally:
        _stop_process(proc)
        CHILD = None
        if log is not None:
            log.close()
        try:
            events_path.unlink()
        except OSError:
            pass


def _health():
    checks = {
        "runner": True,
        "vllm_python": VLLM_PYTHON.exists(),
        "model": (MODEL / "config.json").exists(),
        "stats": STATS.exists(),
        "bootstrap": (BOOTSTRAP_DIR / "sitecustomize.py").exists(),
        "compiler": Path(CC).exists(),
        "gpu": GPU,
    }
    ok = all(checks[key] for key in ("vllm_python", "model", "stats", "bootstrap", "compiler"))
    return {
        "ok": ok,
        "status": "ok" if ok else "error",
        "model": "Qwen3-8B",
        "detail": "Runner bereit; vLLM startet pro Variante." if ok else "Voraussetzungen fehlen.",
        "checks": checks,
    }


class Handler(BaseHTTPRequestHandler):
    server_version = "TriAttentionRunner/1.0"

    def _send(self, code, payload):
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/health":
            self._send(200, _health())
        else:
            self._send(404, {"ok": False, "error": "not found"})

    def do_POST(self):
        if self.path != "/run":
            self._send(404, {"ok": False, "error": "not found"})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
            payload = json.loads(self.rfile.read(min(length, 2_000_000)).decode("utf-8"))
            task = payload.get("task") or {}
            variant = payload.get("variant") or {}
            if not task.get("id") or not task.get("prompt") or not variant.get("id"):
                raise ValueError("task und variant fehlen.")
            if not LOCK.acquire(blocking=False):
                self._send(409, {"ok": False, "status": "error", "error": "Ein Lauf ist bereits aktiv."})
                return
            try:
                result = _run_variant(task, variant)
            finally:
                LOCK.release()
            if result.get("status") == "error":
                self._send(200, {"ok": False, **result})
            else:
                self._send(200, {"ok": True, **result})
        except Exception as exc:
            self._send(400, {"ok": False, "status": "error", "error": f"{type(exc).__name__}: {exc}"})

    def log_message(self, fmt, *args):
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))


def _shutdown(signum, frame):
    _stop_process(CHILD)
    raise SystemExit(0)


def main():
    signal.signal(signal.SIGTERM, _shutdown)
    signal.signal(signal.SIGINT, _shutdown)
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8093)
    args = parser.parse_args()
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"TriAttention runner on http://{args.host}:{args.port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
