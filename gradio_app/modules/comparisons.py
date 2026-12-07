"""Evidence used by the workshop, without substituting summaries for measurements."""

from __future__ import annotations

import plotly.graph_objects as go

from modules.presentation import (
    date_label,
    finite,
    kv_result_set,
    number,
    status_label,
    strata_placements,
)

BLUE = "#0074ac"
SLATE = "#465866"
KV_HEADERS = ["Variante", "Max. KV-Einträge", "Cache-Eingriffe", "Ausgabe · Token/s", "Testende"]
STRATA_HEADERS = ["Variante", "Startstatus", "GPU · MiB", "RAM · MiB", "Erster Token · ms", "Ausgabe · Token/s"]
TTS_HEADERS = ["Variante", "Erster Block · ms", "Synthese · ms", "RTF", "Status"]
SPEECH_LABELS = {"sopro-file": "Sopro · Datei", "sopro-stream": "Sopro · Streaming", "omni": "OmniVoice · Datei"}


def provenance(run: dict) -> str:
    mode = "Live-Messung" if run.get("origin") == "live" else "Aufzeichnung"
    return f"{mode} · {date_label(run['created_at'])}" if run.get("created_at") else mode


def measured(run: dict | None) -> bool:
    return bool(run and run.get("kind") == "measurement")


def _figure(**kwargs) -> go.Figure:
    fig = go.Figure()
    fig.update_layout(
        template="plotly_white", margin=dict(l=12, r=14, t=18, b=14), height=300,
        font=dict(family="Open Sans, sans-serif", color="#33424a"), **kwargs,
    )
    return fig


def _kv_label(variant: dict) -> str:
    return "Full Attention" if variant.get("id") == "full" else f"TriAttention · {number(variant.get('budget_tokens'))}"


def kv_plot(run: dict, task: str) -> go.Figure | None:
    if not measured(run):
        return None
    variants, _, series = kv_result_set(run, task)
    fig = _figure(xaxis_title="Generierte Tokens", yaxis_title="KV-Einträge",
                  legend=dict(orientation="h", y=1.02, yanchor="bottom"))
    for variant in variants:
        values = series.get(variant["id"]) or {}
        xs, ys = values.get("tokens") or [], values.get("kv_entries") or []
        if not xs or len(xs) != len(ys):
            continue
        points = [(x, y) for x, y in zip(xs, ys, strict=True) if finite(x) and finite(y)]
        if not points:
            continue
        x, y = zip(*points, strict=True)
        label = _kv_label(variant)
        color, dash = (SLATE, "dash") if variant["id"] == "full" else (BLUE, "solid")
        fig.add_scatter(x=x, y=y, name=label, mode="lines" if len(x) > 1 else "markers",
                        line=dict(color=color, dash=dash, width=2.5))
        budget = variant.get("budget_tokens")
        if finite(budget):
            fig.add_shape(type="line", xref="paper", x0=0, x1=1, y0=budget, y1=budget,
                          line=dict(color=SLATE, dash="dot", width=1), layer="below")
        first = kv_first_eviction(run, task, variant["id"])
        if first is not None:
            first_y = next((point_y for point_x, point_y in reversed(points) if point_x == first), None)
            if first_y is not None:
                fig.add_scatter(x=[first], y=[first_y], name="Erste Eviction", mode="markers",
                                marker=dict(color=BLUE, size=9, symbol="diamond"))
    if not fig.data:
        return None
    fig.update_xaxes(rangemode="tozero", automargin=True)
    fig.update_yaxes(rangemode="tozero", automargin=True)
    return fig


def kv_first_eviction(run: dict, task: str, variant_id: str) -> float | None:
    _, results, series = kv_result_set(run, task)
    values = (series.get(variant_id) or {}).get("evictions") or []
    if not values:
        events = (results.get(variant_id) or {}).get("events") or []
        values = [event.get("token") for event in events if isinstance(event, dict)]
    return min((v for v in values if finite(v)), default=None)


def kv_summary(run: dict, task: str) -> tuple[list, str]:
    variants, results, series = kv_result_set(run, task)
    rows = []
    for variant in variants:
        item = results.get(variant["id"])
        if not item:
            continue
        status = "Ausgabelimit erreicht" if item.get("status") == "truncated" or item.get("truncated") else status_label(item.get("status"))
        if item.get("status") == "complete" and isinstance(item.get("correct"), bool):
            status = "korrekt" if item["correct"] else "nicht korrekt"
        rows.append([_kv_label(variant), number(item.get("kv_peak")), number(item.get("evictions")),
                     number(item.get("decode_tps"), 1), status])
    baseline, optimized = results.get("full") or {}, results.get("2048") or {}
    peak_full, peak_tri = baseline.get("kv_peak"), optimized.get("kv_peak")
    observations = []
    if finite(peak_full) and peak_full > 0 and finite(peak_tri):
        change = 100 * (1 - peak_tri / peak_full)
        if change > 0:
            observations.append(f"**Speicherbedarf des Caches:** {number(change, 1)} % weniger Einträge am jeweiligen Höchststand ({number(peak_full)} → {number(peak_tri)}). Das schafft Spielraum für mehr Kontext. Gemessen wurden Einträge, nicht der gesamte Grafikspeicher.")
        else:
            observations.append("**Cache-Belegung:** TriAttention senkte den Höchststand in diesem Lauf nicht.")
    first = kv_first_eviction(run, task, "2048")
    if first is not None:
        qualifier = "etwa " if (series.get("2048") or {}).get("x_unit") == "generated_tokens_estimate" else ""
        observations.append(f"Die Raute markiert den ersten Eingriff: Nach {qualifier}**{number(first)} ausgegebenen Tokens** entfernt TriAttention zum ersten Mal Cache-Einträge.")
    elif optimized.get("status") in ("complete", "truncated") and optimized.get("evictions") == 0:
        observations.append("TriAttention hat in diesem Lauf keine Einträge entfernt. Der kurze Test zeigt, warum ein Cache-Budget erst bei ausreichend langem Kontext einen Unterschied macht.")
    speed_full, speed_tri = baseline.get("decode_tps"), optimized.get("decode_tps")
    if finite(speed_full) and finite(speed_tri):
        faster = "TriAttention gab hier schneller aus." if speed_tri > speed_full else ("Hier gab es keinen Geschwindigkeitsgewinn." if speed_tri == speed_full else "TriAttention gab hier etwas langsamer aus." if speed_tri >= 0.9 * speed_full else "TriAttention gab hier langsamer aus.")
        observations.append(f"**Ausgabetempo:** {number(speed_full, 1)} → {number(speed_tri, 1)} Token/s. {faster}")
    if any(item.get("status") == "truncated" or item.get("truncated") for item in (baseline, optimized)):
        observations.append("**Antwortqualität offen:** Das Modell durfte nur eine feste Zahl neuer Tokens erzeugen. Mindestens ein Lauf endete an diesem Limit, bevor die Aufgabe abschließend bewertet werden konnte. Das Limit ist unabhängig von der Größe des KV-Caches.")
    elif all(item.get("status") == "complete" and item.get("correct") is True for item in (baseline, optimized)):
        observations.append("**Antwortqualität:** Beide Endantworten stimmen für diese Aufgabe mit der Referenz überein.")
    elif any(item.get("status") == "complete" and item.get("correct") is False for item in (baseline, optimized)):
        observations.append("**Antwortqualität:** Mindestens eine Endantwort stimmt nicht mit der Referenz überein.")
    return rows, "\n\n".join(observations)


def strata_pair(run: dict | None) -> tuple[dict, list[dict]]:
    if not measured(run):
        return {}, []
    for task in run.get("tasks", []):
        rows = strata_placements(run, task.get("id"))
        baseline = next((row for row in rows if row.get("placement_id") == "gpu-only"), None)
        optimized = next((row for row in rows if row.get("placement_id") in {"strata-gguf", "strata-live", "strata"}), None)
        pair = [row for row in (baseline, optimized) if row]
        if pair:
            return task, pair
    return {}, []


def strata_compatible(run: dict, rows: list[dict]) -> bool:
    comparison = (run.get("instrumentation") or {}).get("comparison_rule", "")
    return (
        len(rows) == 2
        and rows[0].get("placement_id") == "gpu-only"
        and rows[1].get("placement_id") == "strata-gguf"
        and (run.get("source") or {}).get("context") is not None
        and all(part in comparison for part in ("gleiche GGUF", "gleicher Prompt", "gleicher Kontext"))
    )


def strata_observation(run: dict, rows: list[dict]) -> str:
    baseline = next((row for row in rows if row.get("placement_id") == "gpu-only"), {})
    strata = next((row for row in rows if row.get("placement_id") != "gpu-only"), {})
    answered = strata.get("status") in ("complete", "truncated")
    if baseline.get("status") == "oom":
        text = "Der GPU-only-Versuch ist mit **Out of Memory** fehlgeschlagen."
        if not answered:
            return text + " Für Strata ist hier keine erfolgreiche Antwort belegt."
        if strata_compatible(run, rows):
            return text + " Mit derselben GGUF, demselben Prompt und Kontextlimit hat Strata geantwortet."
        return text + " Strata hat geantwortet; identische Testbedingungen sind hier nicht belegt."
    if baseline.get("status") in ("incompatible", "format_error"):
        return "Die GPU-only-Probe scheitert am Format oder Loader. Das ist kein Nachweis für Speichermangel."
    if baseline.get("status") in ("complete", "truncated"):
        text = "GPU-only hat in dieser Konfiguration geantwortet."
        if answered:
            text += " Strata hat ebenfalls geantwortet; interessant ist jetzt, wie der Speicher genutzt wird."
        speeds = [strata_speed(row) for row in rows]
        if strata_compatible(run, rows) and all(row.get("status") == "complete" for row in rows) and all(finite(speed) and speed > 0 for speed in speeds):
            ratio = speeds[1] / speeds[0]
            text += f" **Ausgabetempo:** Strata erreicht {number(ratio, 2)}× die Rate von llama.cpp."
        return text
    if answered:
        return "Strata hat geantwortet. Ohne belastbare GPU-only-Referenz bleiben Startfähigkeit und Zeitpreis der Auslagerung im direkten Vergleich offen."
    return "Für diese Konfiguration ist noch kein erfolgreicher Start belegt."


def strata_speed(row: dict):
    # SSE chunks do not necessarily correspond to tokens.
    return None if row.get("decode_tps_source") == "stream-chunks" else row.get("decode_tps")


def strata_table(rows: list[dict]) -> list[list[str]]:
    def start_status(row):
        status = row.get("status")
        if status in ("complete", "truncated"):
            return "antwortet" if status == "complete" else "antwortet · Ausgabelimit"
        if status == "oom":
            phase = {"load": "Laden", "startup": "Start", "prefill": "Prefill", "decode": "Decode"}.get(row.get("error_phase"))
            return f"OOM · {phase or 'Phase nicht gemeldet'}"
        if status in ("incompatible", "format_error"):
            return "Format/Loader inkompatibel"
        return status_label(status)

    return [["llama.cpp · GPU-only" if row.get("placement_id") == "gpu-only" else "Strata · GPU + RAM",
             start_status(row), number(row.get("gpu_vram_mib")), number(row.get("host_ram_mib")),
             number(row.get("ttft_ms")), number(strata_speed(row), 1)] for row in rows]


def speech_table(results: dict) -> list[list[str]]:
    return [[SPEECH_LABELS[key], number(result.get("first_audio_ms")), number(result.get("synthesis_ms")),
             number(result.get("rtf"), 3), result.get("error") or "gemessen"]
            for key, result in results.items()]


def speech_plot(results: dict) -> go.Figure | None:
    pairs = [(SPEECH_LABELS[key], row) for key, row in results.items() if not row.get("error")]
    if not pairs:
        return None
    fig = _figure(xaxis_title="Millisekunden ab Synthesestart (Worker)", showlegend=False)
    labels = [label for label, _ in pairs]
    starts = [row.get("first_audio_ms") for _, row in pairs]
    times = [row.get("synthesis_ms") for _, row in pairs]
    fig.add_bar(name="Synthese fertig", x=times, y=labels, orientation="h", marker_color="#d9e2e8")
    fig.add_scatter(name="Erster Block", x=starts, y=labels, mode="markers",
                    marker=dict(color=BLUE, size=11, symbol="diamond"))
    fig.update_xaxes(rangemode="tozero", automargin=True)
    fig.update_yaxes(autorange="reversed", automargin=True)
    return fig


def speech_observation(results: dict) -> str:
    file, stream = results.get("sopro-file", {}), results.get("sopro-stream", {})
    if file.get("error") or stream.get("error") or not (file and stream):
        return "Für den kontrollierten Vergleich fehlen noch beide Sopro-Modi als erfolgreiche Messung."

    def compare(key):
        a, b = stream.get(key), file.get(key)
        if not finite(a) or not finite(b):
            return "nicht vergleichbar"
        if a == b:
            return "gleichauf"
        return "Streaming liegt vorn" if a < b else "Datei liegt vorn"

    return f"**Erster Block:** {compare('first_audio_ms')}. **Synthese fertig:** {compare('synthesis_ms')}."
