"""Formatting helpers shared by the three Gradio tabs.

The module contains no Gradio imports. It turns gateway JSON into small,
predictable values that the UI can render.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import pandas as pd

KV_COLUMNS = [
    "Variante",
    "Budget",
    "Prompt",
    "Ausgabe",
    "Decode",
    "Peak KV",
    "Evictions",
    "Status",
    "Antwort",
]
STRATA_COLUMNS = [
    "Lauf",
    "Status",
    "GPU-VRAM",
    "Host-RAM",
    "Erster Token",
    "Decode",
    "Platzierung",
    "Quelle",
]
TTS_COLUMNS = [
    "Engine",
    "Modus",
    "Erster Block (Worker)",
    "Synthese",
    "RTF",
    "Audio",
    "Status",
]
STATUS_LABELS = {
    "complete": "vollständig",
    "truncated": "abgeschnitten",
    "error": "Fehler",
    "oom": "OOM",
    "incompatible": "inkompatibel",
    "not_run": "nicht getestet",
    "pending": "läuft",
}
ORIGIN_LABELS = {
    "live": "Live-Messung",
    "imported": "Aufzeichnung",
    "fixture": "Test-Fixture · nicht referenzfähig",
}


def number(value: Any, digits: int = 0) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return "—"
    text = f"{value:,.{digits}f}"
    return text.replace(",", "X").replace(".", ",").replace("X", ".")


def short(value: Any, length: int = 130) -> str:
    text = " ".join(str(value or "").split())
    return text if len(text) <= length else text[: length - 1] + "…"


def date_label(value: Any) -> str:
    if not value:
        return "—"
    try:
        return datetime.fromisoformat(str(value)).strftime("%d.%m.%Y, %H:%M")
    except ValueError:
        return str(value)


def status_label(value: Any) -> str:
    return STATUS_LABELS.get(str(value), str(value or "—"))


def task_choices(data: dict) -> list[tuple[str, str]]:
    return [
        (str(task.get("label", task.get("id"))), str(task.get("id")))
        for task in data.get("tasks", [])
    ]


def task_for(data: dict, task_id: str | None) -> dict | None:
    for task in data.get("tasks", []):
        if str(task.get("id")) == str(task_id):
            return task
    tasks = data.get("tasks", [])
    return tasks[0] if tasks else None


def select_run(data: dict) -> dict | None:
    return data.get("recording") or data.get("preview")


def kv_result_set(run: dict | None, task_id: str) -> tuple[list[dict], dict, dict]:
    if not run:
        return [], {}, {}
    variants = run.get("variants") or []
    results = (run.get("results") or {}).get(task_id, {})
    series = (run.get("series") or {}).get(task_id, {})
    return variants, results, series


def kv_rows(run: dict | None, task_id: str) -> list[list[Any]]:
    variants, results, _ = kv_result_set(run, task_id)
    rows: list[list[Any]] = []
    for variant in variants:
        result = results.get(variant.get("id"), {})
        budget = variant.get("budget_tokens")
        rows.append(
            [
                variant.get("label", variant.get("id")),
                "—" if budget is None else number(budget),
                number(result.get("prompt_tokens")),
                number(result.get("answer_tokens")),
                "—" if not isinstance(result.get("decode_tps"), (int, float))
                else f"{number(result['decode_tps'], 1)} t/s",
                number(result.get("kv_peak")),
                number(result.get("evictions")),
                status_label(result.get("status", "pending")),
                short(result.get("answer") or result.get("error") or "—"),
            ]
        )
    return rows


def kv_plot(run: dict | None, task_id: str) -> pd.DataFrame:
    variants, results, series = kv_result_set(run, task_id)
    rows: list[dict[str, Any]] = []
    maximum = 0
    for variant in variants:
        values = series.get(variant.get("id"), {})
        tokens = values.get("tokens") or []
        entries = values.get("kv_entries") or []
        if not entries and results.get(variant.get("id")):
            result = results[variant.get("id")]
            tokens = [0, result.get("answer_tokens") or result.get("prompt_tokens") or 0]
            entries = [result.get("prompt_tokens") or 0, result.get("kv_peak") or 0]
        for token, entry in zip(tokens, entries, strict=False):
            if isinstance(token, (int, float)) and isinstance(entry, (int, float)):
                rows.append(
                    {
                        "Generierte Tokens": token,
                        "KV-Einträge": entry,
                        "Reihe": variant.get("label", variant.get("id")),
                    }
                )
                maximum = max(maximum, int(token))
    for variant in variants:
        budget = variant.get("budget_tokens")
        if isinstance(budget, int) and maximum:
            rows.append(
                {
                    "Generierte Tokens": 0,
                    "KV-Einträge": budget,
                    "Reihe": f"Budget {number(budget)}",
                }
            )
            rows.append(
                {
                    "Generierte Tokens": maximum,
                    "KV-Einträge": budget,
                    "Reihe": f"Budget {number(budget)}",
                }
            )
    if not rows:
        return pd.DataFrame(
            {
                "Generierte Tokens": pd.Series(dtype="int64"),
                "KV-Einträge": pd.Series(dtype="float64"),
                "Reihe": pd.Series(dtype="str"),
            }
        )
    return pd.DataFrame(rows)


def kv_reading(run: dict | None, task_id: str) -> str:
    variants, results, series = kv_result_set(run, task_id)
    if not run:
        return "Lade eine Aufzeichnung oder starte einen Live-Lauf."
    if not results:
        return (
            "Für diese Aufgabe liegt in der geladenen Messung kein Lauf vor. "
            "Die lange Aufgabe enthält die belegte Eviction."
        )
    steps: list[str] = []
    for variant in variants:
        result = results.get(variant.get("id"))
        if not result:
            continue
        if result.get("status") not in ("complete", "truncated"):
            steps.append(
                f"{variant.get('label')}: {result.get('error') or status_label(result.get('status'))}."
            )
    optimized = next(
        (variant for variant in variants if variant.get("method") == "triattention"),
        None,
    )
    if optimized:
        result = results.get(optimized.get("id"), {})
        events = result.get("events") or []
        if events:
            first = series.get(optimized.get("id"), {}).get("evictions") or []
            first_token = min(first) if first else events[0].get("token")
            steps.append(
                f"TriAttention greift ab Token {number(first_token)} ein; danach pendelt "
                "die Belegung um das Budget. Full Attention wächst weiter."
            )
        elif result.get("status") in ("complete", "truncated"):
            steps.append(
                "In diesem Lauf bleibt der Cache unter dem Budget; TriAttention "
                "verdrängt nichts. Das ist ein Kontrolllauf, kein Beleg für die "
                "Wirkung des Budgets."
            )
    if run.get("reference_eligible") is False:
        steps.append(
            "Mindestens eine Variante hat das Ausgabelimit erreicht; die "
            "Endantwort ist kein Vollständigkeits- oder Trefferquoten-Nachweis."
        )
    if not steps:
        steps.append(
            "Die Tabelle zeigt die beobachteten Werte. Ein Unterschied im Cache "
            "ist noch kein Nachweis für die Antwortqualität."
        )
    return " ".join(steps)


def kv_source(run: dict | None, data: dict | None = None) -> str:
    lines: list[str] = []
    if run:
        source = run.get("source") or {}
        lines.extend(
            [
                f"**Quelle:** {ORIGIN_LABELS.get(run.get('origin'), run.get('origin', '—'))}"
                f" · {date_label(run.get('created_at'))}",
                f"**Messung:** {run.get('title', '—')}",
            ]
        )
        for label, key in (
            ("Modell", "model"),
            ("Engine", "engine"),
            ("Commit", "commit"),
            ("Hardware", "hardware"),
            ("Software", "software"),
            ("Hinweis", "notes"),
        ):
            if source.get(key):
                lines.append(f"**{label}:** {source[key]}")
        instrumentation = run.get("instrumentation") or {}
        if instrumentation:
            lines.append(
                "**Zählweise:** KV-Einträge; Budget enthält den Prompt; "
                f"Prefix-Reuse {'an' if instrumentation.get('prefix_reuse') else 'aus'}."
            )
        if run.get("kind") == "preview":
            lines.append("**Grenze:** Testvorschau, nicht referenzfähig.")
        elif run.get("reference_eligible") is False:
            lines.append(
                "**Grenze:** Keine vollständige Referenz; mindestens eine Variante "
                "hat das Ausgabelimit erreicht."
            )
    else:
        lines.append("Noch keine Messung geladen.")
    live = (data or {}).get("live") or {}
    if live:
        lines.append(
            f"**Live-Status:** {live.get('label', 'TriAttention')} · "
            f"{live.get('detail', 'nicht verfügbar')}"
        )
    has_3072 = any(
        isinstance(variant.get("budget_tokens"), int)
        and variant.get("budget_tokens") == 3072
        for variant in ((run or {}).get("variants") or [])
    )
    if not has_3072:
        lines.append(
            "**3.072:** Für dieses lokale Messpaket nicht vorhanden; 40,8 % und "
            "2,5× Durchsatz sind Paper-Werte, keine Messung dieser Workstation."
        )
    return "\n\n".join(lines)


def kv_answer_text(run: dict | None, task_id: str) -> str:
    if not run:
        return "Noch keine Messung geladen."
    task = task_for({"tasks": run.get("tasks", [])}, task_id)
    variants, results, _ = kv_result_set(run, task_id)
    lines = []
    if task:
        lines.append(f"**Referenz:** {task.get('reference_answer') or '—'}")
        lines.append(f"**Aufgabe:** {short(task.get('prompt'), 520)}")
    for variant in variants:
        result = results.get(variant.get("id"))
        if not result:
            continue
        state = status_label(result.get("status"))
        answer = result.get("answer") or result.get("error") or "keine Antwort"
        lines.append(
            f"**{variant.get('label')} · {state}:** {short(answer, 1100)}"
        )
    return "\n\n".join(lines) or "Noch keine Antwort in dieser Messung."


def strata_placements(run: dict | None, task_id: str) -> list[dict]:
    if not run:
        return []
    placements = ((run.get("results") or {}).get(task_id, {}) or {}).get(
        "placements", []
    )
    return [row for row in placements if isinstance(row, dict)]


def strata_rows(run: dict | None, task_id: str) -> list[list[Any]]:
    rows: list[list[Any]] = []
    for row in strata_placements(run, task_id):
        rows.append(
            [
                row.get("label") or row.get("placement_id") or "Lauf",
                status_label(row.get("status")),
                f"{number(row.get('gpu_vram_mib'))} MiB"
                if isinstance(row.get("gpu_vram_mib"), (int, float))
                else "—",
                f"{number(row.get('host_ram_mib'))} MiB"
                if isinstance(row.get("host_ram_mib"), (int, float))
                else "—",
                f"{number(row.get('ttft_ms'))} ms"
                if isinstance(row.get("ttft_ms"), (int, float))
                else "—",
                f"{number(row.get('decode_tps'), 1)} t/s"
                if isinstance(row.get("decode_tps"), (int, float))
                else "—",
                row.get("placement") or "—",
                row.get("metrics_source") or row.get("source") or "—",
            ]
        )
    return rows


def strata_reading(run: dict | None, task_id: str) -> str:
    if not run:
        return (
            "Lade die A/B-Aufzeichnung oder starte den vorbereiteten Strata-Lauf. "
            "Ohne zwei erfolgreiche, vergleichbare Läufe gibt es keinen Durchsatzquotienten."
        )
    rows = ((run.get("results") or {}).get(task_id, {}) or {}).get("placements", [])
    if not rows:
        return "Für diese Testanfrage liegt kein Lauf vor."
    successful = [
        row for row in rows if row.get("status") in ("complete", "truncated")
    ]
    gpu_only = next((row for row in rows if row.get("placement_id") == "gpu-only"), None)
    if gpu_only and gpu_only.get("status") in ("complete", "truncated"):
        text = (
            "Die GPU-only-Referenz hat auf dieser 3090 geantwortet. "
            "Das belegt den Start, nicht automatisch eine gute Platzierung für längere Kontexte."
        )
    elif gpu_only:
        text = (
            "Die GPU-only-Referenz ist nicht erfolgreich; sie liefert keinen "
            "belastbaren Vergleich für eine Auslagerungsentscheidung."
        )
    else:
        text = (
            "Eine GPU-only-Referenz fehlt in diesem Datenstand. Die belastbare "
            "Aussage bleibt: Diese Strata-Konfiguration hat geantwortet."
        )
    if len(successful) >= 2:
        text += (
            " Zwei erfolgreiche, vergleichbare Läufe liegen vor; ein Durchsatzfaktor "
            "darf nur aus diesen beiden berechnet werden."
        )
    else:
        text += (
            " Es fehlen zwei erfolgreiche Vergleichsläufe; der Durchsatzfaktor bleibt leer."
        )
    if run.get("reference_eligible") is False:
        text += " Die Aufzeichnung ist nicht als vollständige Referenz markiert."
    return text


def strata_source(run: dict | None, data: dict | None = None) -> str:
    lines: list[str] = []
    if run:
        source = run.get("source") or {}
        lines.extend(
            [
                f"**Quelle:** {ORIGIN_LABELS.get(run.get('origin'), run.get('origin', '—'))}"
                f" · {date_label(run.get('created_at'))}",
                f"**Messung:** {run.get('title', '—')}",
            ]
        )
        for label, key in (
            ("Engine", "engine"),
            ("Hardware", "hardware"),
            ("Modell", "model"),
            ("Quantisierung", "quantization"),
            ("Kontext", "context"),
            ("Slots", "slots"),
            ("Hinweis", "notes"),
        ):
            if source.get(key):
                lines.append(f"**{label}:** {source[key]}")
        if run.get("reference_eligible") is False:
            lines.append("**Grenze:** Nicht als vollständige Referenz markiert.")
    else:
        lines.append("Noch keine Aufzeichnung geladen.")
    live = (data or {}).get("live") or {}
    if live:
        lines.append(
            f"**Live-Status:** {live.get('label', 'Strata')} · "
            f"{live.get('detail', 'nicht verfügbar')}"
        )
    return "\n\n".join(lines)


def strata_answer_text(run: dict | None, task_id: str) -> str:
    if not run:
        return "Noch keine Messung geladen."
    task = task_for({"tasks": run.get("tasks", [])}, task_id)
    rows = ((run.get("results") or {}).get(task_id, {}) or {}).get(
        "placements", []
    )
    lines = []
    if task:
        lines.append(f"**Referenz:** {task.get('reference') or '—'}")
        lines.append(f"**Testanfrage:** {short(task.get('prompt'), 520)}")
    for row in rows:
        lines.append(
            f"**{row.get('label') or row.get('placement_id')} · "
            f"{status_label(row.get('status'))}:** "
            f"{short(row.get('answer') or row.get('status_detail') or row.get('error') or '—', 1100)}"
        )
    return "\n\n".join(lines) or "Noch keine Antwort in dieser Messung."


def tts_rows(results: dict[str, dict]) -> list[list[Any]]:
    rows: list[list[Any]] = []
    labels = {"sopro": "Sopro", "omnivoice": "OmniVoice"}
    for engine, result in results.items():
        label = labels.get(engine, engine.capitalize())
        if not result:
            rows.append([label, "—", "—", "—", "—", "—", "nicht gestartet"])
            continue
        if result.get("error"):
            rows.append(
                [
                    label,
                    "Streaming" if result.get("mode") == "stream" else "Datei",
                    "—",
                    "—",
                    "—",
                    "—",
                    f"Fehler: {short(result['error'], 80)}",
                ]
            )
            continue
        rows.append(
            [
                label,
                "Streaming" if result.get("mode") == "stream" else "Datei",
                f"{number(result.get('first_audio_ms'))} ms",
                f"{number(result.get('synthesis_ms'))} ms",
                number(result.get("rtf"), 3),
                f"{number(result.get('audio_s'), 2)} s",
                "vollständig",
            ]
        )
    return rows


def tts_reading(results: dict[str, dict]) -> str:
    available = {
        name: result
        for name, result in results.items()
        if result and result.get("synthesis_ms") is not None
    }
    if not available:
        return (
            "Keine Engine hat vollständige Messdaten geliefert. Prüfe den Worker-Status "
            "und starte die Durchsage erneut."
        )
    adapter = [
        result.get("adapter_first_ms")
        for result in available.values()
        if isinstance(result.get("adapter_first_ms"), (int, float))
    ]
    adapter_text = (
        f" Am Gradio-Adapter kam der erste Block nach {number(min(adapter))} ms an."
        if adapter
        else " Der Gradio-Adapter hat keinen eigenen Blockzeitpunkt aufgezeichnet."
    )
    resources = []
    for name, result in available.items():
        parts = []
        if isinstance(result.get("cpu_ms"), (int, float)):
            parts.append(f"{number(result['cpu_ms'])} ms CPU")
        if isinstance(result.get("rss_mib"), (int, float)):
            parts.append(f"{number(result['rss_mib'], 1)} MiB Prozess-RAM")
        if isinstance(result.get("gpu_mib"), (int, float)):
            parts.append(f"{number(result['gpu_mib'], 1)} MiB CUDA")
        if parts:
            resources.append(f"{name.capitalize()}: " + ", ".join(parts))
    resource_text = (
        " Worker-Ressourcen: " + "; ".join(resources) + "."
        if resources
        else ""
    )
    if len(available) == 1:
        name, result = next(iter(available.items()))
        return (
            f"Nur {name.capitalize()} hat eine vollständige Messung geliefert. "
            "Ein direkter Vergleich der Startwartezeit fehlt; die Einzelmessung bleibt nutzbar."
            + adapter_text
            + resource_text
        )
    sopro = available.get("sopro")
    omni = available.get("omnivoice")
    if not sopro or not omni:
        return "Für einen direkten Vergleich fehlt eine der beiden Engine-Messungen."
    first_s = sopro.get("first_audio_ms")
    first_o = omni.get("first_audio_ms")
    if not isinstance(first_s, (int, float)) or not isinstance(first_o, (int, float)):
        return "Mindestens eine Engine hat keinen ersten Audioblock gemeldet."
    lead = "Sopro" if first_s <= first_o else "OmniVoice"
    return (
        f"Der erste Block kommt bei {lead} früher. Für eine Live-Antwort zählt "
        "die Zeit bis zum ersten hörbaren Ton; für eine vorproduzierte Datei die "
        "vollständige Synthese. Ein schnellerer RTF allein beantwortet die Startfrage nicht."
        + adapter_text
        + resource_text
    )


def tts_source(status: dict, transport: str) -> str:
    lines = ["**Messpunkt:** erster Audioblock und Synthesezeit kommen vom Worker."]
    for name, label in (("sopro", "Sopro"), ("omnivoice", "OmniVoice")):
        item = status.get(name) or {}
        lines.append(
            f"**{label}:** {item.get('detail', 'nicht erreichbar')} "
            f"({item.get('mode', 'unbekannt')})"
        )
    lines.append(f"**Transport:** {transport}")
    lines.append(
        "**Grenze:** Der Gradio-Weg puffert. Der erste Block am Browser und der "
        "geschätzte Wiedergabestart werden in dieser Fassung nicht als Live-Wert "
        "ausgegeben; die Audios stehen nach Abschluss als WAV bereit."
    )
    return "\n\n".join(lines)
