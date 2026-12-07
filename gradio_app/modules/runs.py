"""Fixed workshop operations against the gateway.

No participant input reaches a model path, a backend command, or an
arbitrary file. The only variable inputs are the documented task/profile
IDs, the prepared speech text, and a mode toggle.
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor

from config import KV_TIMEOUT, MOE_TIMEOUT, TTS_TIMEOUT
from modules.audio import decode_pcm, wav_from_pcm
from modules.gateway import GatewayError, Job, JobStopped
from modules.service import GATEWAY

KV_PROFILES = {"aime25-01", "aime25-11"}
TTS_MODES = {"stream", "batch"}


def run_kv(task_id: str, job: Job) -> Iterator[dict]:
    if task_id not in KV_PROFILES:
        raise GatewayError("Unbekannte KV-Aufgabe.")
    yield from GATEWAY.stream("/api/kv", {"task_id": task_id}, job, KV_TIMEOUT)


def run_moe(task_id: str, job: Job) -> Iterator[dict]:
    if task_id != "study-notes":
        raise GatewayError("Unbekannte Strata-Testanfrage.")
    yield from GATEWAY.stream("/api/moe", {"task_id": task_id}, job, MOE_TIMEOUT)


def run_chat(messages: list[dict], job: Job) -> Iterator[dict]:
    yield from GATEWAY.stream("/api/moe/chat", {"messages": messages}, job, MOE_TIMEOUT)


def _tts_one(engine: str, text: str, mode: str, job: Job) -> dict:
    requested = time.perf_counter()
    chunks: list[bytes] = []
    rate: int | None = None
    result: dict = {}
    adapter_first_ms: float | None = None
    try:
        for event in GATEWAY.stream(
            f"/api/tts/{engine}",
            {"text": text, "mode": "batch" if engine == "omnivoice" else mode},
            job,
            TTS_TIMEOUT,
        ):
            kind = event.get("kind")
            if kind == "audio":
                if adapter_first_ms is None:
                    adapter_first_ms = round((time.perf_counter() - requested) * 1000, 1)
                if rate is None:
                    rate = int(event.get("rate") or 0)
                chunks.append(decode_pcm(event.get("pcm", "")))
            elif kind == "result":
                result = dict(event)
    except JobStopped:
        raise
    except (GatewayError, ValueError) as error:
        return {
            "engine": engine,
            "mode": "batch" if engine == "omnivoice" else mode,
            "error": str(error),
        }
    if not result:
        return {
            "engine": engine,
            "mode": "batch" if engine == "omnivoice" else mode,
            "error": "Der Worker hat keine vollständigen Messdaten geliefert.",
        }
    path = wav_from_pcm(chunks, rate or 0, engine)
    if not path:
        return {
            "engine": engine,
            "mode": "batch" if engine == "omnivoice" else mode,
            "error": "Der Worker hat kein abspielbares Audio geliefert.",
        }
    result.update(
        {
            "engine": engine,
            "mode": "stream" if mode == "stream" and engine == "sopro" else "batch",
            "adapter_first_ms": adapter_first_ms,
            "audio_path": path,
        }
    )
    return result


def run_tts(text: str, mode: str, engines: list[str], job: Job) -> dict[str, dict]:
    if mode not in TTS_MODES:
        raise GatewayError("Unbekannter Audiomodus.")
    chosen = [engine for engine in engines if engine in ("sopro", "omnivoice")]
    if not chosen:
        raise GatewayError("Bitte eine Audio-Engine auswählen.")
    if not text.strip() or len(text.strip()) > 500:
        raise GatewayError("Bitte 1 bis 500 Zeichen eingeben.")
    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=len(chosen)) as pool:
        futures = {
            engine: pool.submit(_tts_one, engine, text.strip(), mode, job)
            for engine in chosen
        }
        results = {engine: future.result() for engine, future in futures.items()}
    for result in results.values():
        if result.get("synthesis_ms") is not None:
            result["roundtrip_ms"] = round((time.perf_counter() - started) * 1000, 1)
    return results
