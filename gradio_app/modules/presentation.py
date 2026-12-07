"""Small formatting and lookup helpers for gateway results."""

import math
from datetime import datetime
from typing import Any

STATUS_LABELS = {
    "complete": "vollständig",
    "truncated": "abgeschnitten",
    "error": "Fehler",
    "oom": "OOM",
    "incompatible": "inkompatibel",
    "not_run": "nicht getestet",
    "pending": "läuft",
}


def finite(value: Any) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


def number(value: Any, digits: int = 0) -> str:
    if not finite(value):
        return "—"
    return f"{value:,.{digits}f}".translate(str.maketrans(",.", ".,"))


def short(value: Any, length: int = 130) -> str:
    text = " ".join(str(value or "").split())
    return text if len(text) <= length else text[: length - 1] + "…"


def date_label(value: Any) -> str:
    try:
        return datetime.fromisoformat(str(value)).strftime("%d.%m.%Y, %H:%M")
    except ValueError:
        return "Datum nicht gemeldet"


def status_label(value: Any) -> str:
    return STATUS_LABELS.get(str(value), "—")


def task_for(run: dict, task_id: str) -> dict | None:
    return next((task for task in run.get("tasks", []) if task.get("id") == task_id), None)


def kv_result_set(run: dict | None, task_id: str) -> tuple[list[dict], dict, dict]:
    run = run or {}
    return (run.get("variants") or [], (run.get("results") or {}).get(task_id, {}),
            (run.get("series") or {}).get(task_id, {}))


def strata_placements(run: dict, task_id: str) -> list[dict]:
    placements = ((run.get("results") or {}).get(task_id) or {}).get("placements", [])
    return [row for row in placements if isinstance(row, dict)]
