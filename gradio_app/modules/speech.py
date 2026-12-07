"""One fixed speech test and an optional host-approved recording of it."""

import json
from datetime import datetime
from pathlib import Path
from shutil import copyfile

from modules.comparisons import SPEECH_LABELS
from modules.gateway import GatewayError, Job
from modules.presentation import finite
from modules.runs import run_tts
from modules.service import GATEWAY

TEXT = "Klar, ich hab dich um 18:25 Uhr am Hauptbahnhof eingeplant. Nimm die S3 von Gleis 4. Die Fahrt dauert 23 Minuten."
MODES = (("sopro-file", "sopro", "batch"), ("sopro-stream", "sopro", "stream"), ("omni", "omnivoice", "batch"))
METRICS = ("first_audio_ms", "synthesis_ms", "rtf", "adapter_first_ms", "audio_s")


def speech_runs(job: Job):
    workers = GATEWAY.status()
    for key, engine, mode in MODES:
        if not (workers.get(engine) or {}).get("ok"):
            yield key, {"error": "Worker nicht verfügbar"}
            continue
        yield key, None
        row = run_tts(TEXT, mode, [engine], job).get(engine) or {}
        yield key, row if row.get("audio_path") and not row.get("error") else {"error": "Messung fehlgeschlagen"}


def _metrics(row: dict) -> dict:
    return {key: row[key] for key in METRICS if finite(row.get(key))}


def capture_recording(directory: Path) -> None:
    with_job = Job("speech-capture")
    try:
        rows = {key: row for key, row in speech_runs(with_job) if row and row.get("audio_path")}
    finally:
        with_job.close()
    if not {"sopro-file", "sopro-stream"}.issubset(rows):
        raise GatewayError("Zum Aufzeichnen müssen beide Sopro-Messungen erfolgreich sein.")
    directory.mkdir(parents=True, exist_ok=False)
    for key, row in rows.items():
        copyfile(row["audio_path"], directory / f"{key}.wav")
    payload = {"text": TEXT, "created_at": datetime.now().astimezone().isoformat(),
               "results": {key: _metrics(row) for key, row in rows.items()}}
    (directory / "speech.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def load_recording(directory: Path) -> tuple[str, dict]:
    try:
        payload = json.loads((directory / "speech.json").read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or payload.get("text") != TEXT or not isinstance(payload.get("results"), dict):
            return "", {}
        results = {}
        for key in SPEECH_LABELS:
            row = payload["results"].get(key)
            audio = directory / f"{key}.wav"
            if isinstance(row, dict) and finite(row.get("synthesis_ms")) and audio.is_file():
                results[key] = {**_metrics(row), "audio": audio.read_bytes()}
        return payload.get("created_at", ""), results
    except (OSError, ValueError):
        return "", {}
