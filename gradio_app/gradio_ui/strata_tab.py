"""Strata tab: concrete placement and latency evidence on one workstation."""

from __future__ import annotations

import contextlib
from collections.abc import Iterator

import gradio as gr

from modules.feedback import strata_apply, strata_prediction
from modules.gateway import GatewayError, JobStopped
from modules.presentation import (
    STRATA_COLUMNS,
    date_label,
    select_run,
    strata_answer_text,
    strata_reading,
    strata_rows,
    strata_source,
)
from modules.runs import run_moe
from modules.service import GATEWAY, JOBS, session_key

TASK_ID = "assistant-brief"
PREDICTION_CHOICES = [
    ("Ja, die GPU-only-Konfiguration reicht für 24 GB.", "yes"),
    ("Nein, ohne Auslagerung startet sie nicht.", "offload"),
    ("Das ist ohne getrennte Speicherplatzierung nicht belastbar.", "unknown"),
]
APPLY_CHOICES = [
    ("Mit größerem Kontext wiederholen und Start, TTFT und VRAM/Host-RAM messen.", "context"),
    ("Zuerst die GPU-only-Referenz mit derselben GGUF sauber belegen.", "gpu_only"),
    ("Die vorhandene Strata-Zeile reicht als Planungsbeleg.", "trust"),
]

INTRO = """
Qwen4-35B-A3B ist ein Mixture-of-Experts-Modell. Pro Token wird ein Teil der
Parameter aktiviert. Die Laufzeit braucht dennoch Zugriff auf die Gewichte der
jeweils gewählten Experten. Strata verteilt Modellteile je nach Konfiguration
zwischen GPU und Host. Wir prüfen, was der Lauf auf einer RTX 3090 mit 24 GB
tatsächlich zeigt.

[Strata 0.2.26](https://github.com/Niko1221/Strata/releases/tag/v0.2.26) · Führt die
Qwen4-Unterstützung und die aufgeführte 3090-Probe. [Strata-Modellkarte](https://huggingface.co/strata-engine/Qwen4-35B-A3B-Strata) ·
Enthält Modellpakete und die separate Lookup-Datei.
"""


def _status(data: dict | None, run: dict | None) -> str:
    parts = []
    if data:
        live = data.get("live") or {}
        parts.append(
            f"**Live:** {live.get('label', 'Strata')} · "
            f"{live.get('detail', 'nicht verfügbar')}"
        )
        if live.get("placement"):
            parts.append(f"**Gemeldete Platzierung:** {live['placement']}")
    if run:
        mode = "Testvorschau" if run.get("kind") == "preview" else "Aufzeichnung"
        parts.append(
            f"**{mode}:** {run.get('title', 'Messung')} · "
            f"{date_label(run.get('created_at'))}"
        )
        if run.get("reference_eligible") is False:
            parts.append("**Hinweis:** nicht als vollständige Referenz markiert.")
    return "\n\n".join(parts) or "**Live-Status:** noch nicht geprüft."


def _view(run: dict | None, prediction: str, data: dict | None) -> tuple:
    return (
        _status(data, run),
        strata_prediction(prediction, run, TASK_ID),
        strata_rows(run, TASK_ID),
        strata_reading(run, TASK_ID),
        strata_answer_text(run, TASK_ID),
        strata_source(run, data),
    )


def load_prepared(prediction: str):
    try:
        data = GATEWAY.moe_data()
    except GatewayError as error:
        return (
            f"**Fehler:** {error}",
            strata_prediction(prediction),
            [],
            "Keine Messung geladen.",
            "Keine Messung geladen.",
            "Gateway nicht erreichbar.",
        )
    run = select_run(data)
    if run is None:
        return (
            "**Keine Aufzeichnung:** Die Station wartet auf einen verifizierten Lauf.",
            strata_prediction(prediction),
            [],
            "Ohne Aufzeichnung bleibt die Tabelle leer.",
            "Keine Messung geladen.",
            "Keine Quelle geladen.",
        )
    return _view(run, prediction, data)


def _partial_run(data: dict) -> dict:
    return {
        "kind": "measurement",
        "origin": "live",
        "title": "Live-Messung · Strata",
        "created_at": None,
        "reference_eligible": None,
        "tasks": data.get("tasks", []),
        "results": {TASK_ID: {"placements": []}},
        "source": data.get("live") or {},
    }


def live_run(prediction: str, request: gr.Request) -> Iterator[tuple]:
    session = session_key(request)
    job = JOBS.begin(session)
    try:
        try:
            data = GATEWAY.moe_data()
        except GatewayError as error:
            yield (
                f"**Fehler:** {error}",
                strata_prediction(prediction),
                [],
                "Keine Messung geladen.",
                "Keine Messung geladen.",
                "Gateway nicht erreichbar.",
            )
            return
        partial = _partial_run(data)
        yield (
            _status(data, None) + "\n\n**Lauf:** wird vorbereitet …",
            strata_prediction(prediction, partial if "partial" in locals() else None),
            [],
            "Die vorbereitete Testanfrage wird gestartet.",
            "Noch keine Antwort.",
            strata_source(None, data),
        )
        for event in run_moe(TASK_ID, job):
            kind = event.get("kind")
            if kind in ("queue", "started", "status"):
                note = event.get("text") or ("Lauf aktiv." if kind == "started" else "Wartet.")
                yield (
                    _status(data, None) + f"\n\n**Lauf:** {note}",
                    strata_prediction(prediction, partial if "partial" in locals() else None),
                    strata_rows(partial, TASK_ID),
                    "Der Lauf ist aktiv.",
                    "Noch keine Antwort.",
                    strata_source(None, data),
                )
            elif kind == "result":
                result = event.get("result") or {}
                partial["results"][TASK_ID]["placements"] = [result]
                yield (
                    _status(data, None) + "\n\n**Lauf:** Ergebnis eingetroffen.",
                    strata_prediction(prediction, partial if "partial" in locals() else None),
                    strata_rows(partial, TASK_ID),
                    strata_reading(partial, TASK_ID),
                    strata_answer_text(partial, TASK_ID),
                    strata_source(None, data),
                )
            elif kind == "run":
                yield _view(event.get("run") or partial, prediction, data)
    except JobStopped:
        yield (
            "**Status:** Lauf gestoppt.",
            strata_prediction(prediction, partial if "partial" in locals() else None),
            [],
            "Der Lauf wurde auf der Client-Seite getrennt.",
            "Keine neue Antwort.",
            "Stopp angefordert.",
        )
    except GatewayError as error:
        yield (
            f"**Fehler:** {error}",
            strata_prediction(prediction, partial if "partial" in locals() else None),
            [],
            "Keine vollständige Messung.",
            "Keine neue Antwort.",
            "Der Lauf konnte nicht abgeschlossen werden.",
        )
    finally:
        JOBS.end(job)


def stop_run(request: gr.Request):
    if JOBS.stop(session_key(request)):
        return "**Stopp angefordert.** Der aktuelle Gradio-Lauf wird getrennt."
    return "**Kein aktiver Lauf** in dieser Sitzung."


def update_prediction(prediction: str):
    run = None
    with contextlib.suppress(GatewayError):
        run = select_run(GATEWAY.moe_data())
    return strata_prediction(prediction, run, TASK_ID)


def apply_feedback(choice: str):
    try:
        data = GATEWAY.moe_data()
    except GatewayError:
        data = {}
    return strata_apply(choice, select_run(data), TASK_ID)


def build_strata_tab() -> None:
    with gr.Tab("Strata"):
        with gr.Column(elem_classes=["lab-question"]):
            gr.Markdown("### Läuft Qwen4-35B-A3B auf einer RTX 3090?")
            gr.Markdown(INTRO, elem_classes=["lab-intro"])

        prediction = gr.Radio(
            choices=PREDICTION_CHOICES,
            value="unknown",
            label="Vorhersage",
        )
        gr.Markdown(
            "**Testanfrage:** Assistenzlauf · Leitstelle. Dateigröße, belegter VRAM "
            "und aktiver Parameteranteil sind getrennte Größen.",
            elem_classes=["lab-note"],
        )
        with gr.Row():
            load_btn = gr.Button("Aufzeichnung laden", variant="secondary")
            live_btn = gr.Button("Strata-Lauf starten", variant="primary")
            stop_btn = gr.Button("Stoppen", variant="secondary")
        prediction_note = gr.Markdown(
            value=strata_prediction("unknown")
        )
        stop_note = gr.Markdown(
            value="Kein aktiver Lauf.",
            elem_classes=["lab-note"],
        )

        gr.Markdown("### Startstatus und Laufzeit")
        status = gr.Markdown(
            value="**Startstatus:** noch nicht geladen. Lade die A/B-Aufzeichnung "
            "oder starte den vorbereiteten Strata-Lauf.",
            elem_classes=["lab-status"],
        )
        table = gr.Dataframe(
            headers=STRATA_COLUMNS,
            value=[],
            datatype="str",
            type="array",
            interactive=False,
            wrap=True,
            max_height=300,
            max_chars=120,
            column_widths=["22%", "10%", "11%", "11%", "11%", "10%", "15%", "10%"],
            elem_classes=["lab-result"],
        )
        reading = gr.Markdown(
            value="Lade die A/B-Aufzeichnung oder starte den vorbereiteten Lauf."
        )
        with gr.Accordion("Referenz und Endantworten", open=False):
            answer = gr.Markdown(value="Noch keine Messung geladen.")
        with gr.Accordion("Quellen, Messbedingungen und Logauszug", open=False):
            source = gr.Markdown(value="Noch keine Quelle geladen.")
            gr.Markdown(
                "Das Gateway liefert keinen separaten Log-Stream. Engine, GGUF, "
                "Kontext und die gemeldete Platzierung stehen in den Metadaten; "
                "ein OOM oder Formatfehler wird als eigener Status geführt."
            )

        gr.Markdown("### Anwenden")
        gr.Markdown(
            "Der Assistent soll längere Tool-Ergebnisse verarbeiten. Welche Messung "
            "wiederholst du mit mehr Kontext, bevor du diese Konfiguration einplanst?"
        )
        apply_choice = gr.Radio(choices=APPLY_CHOICES, label="Deine Entscheidung")
        apply_btn = gr.Button("Entscheidung prüfen", variant="secondary")
        apply_note = gr.Markdown(value="Wähle eine Entscheidung und prüfe sie.")

        load_btn.click(
            load_prepared,
            inputs=[prediction],
            outputs=[status, prediction_note, table, reading, answer, source],
            queue=False,
        )
        live_btn.click(
            live_run,
            inputs=[prediction],
            outputs=[status, prediction_note, table, reading, answer, source],
            concurrency_limit=1,
        )
        stop_btn.click(stop_run, outputs=stop_note, queue=False)
        prediction.change(
            update_prediction,
            inputs=[prediction],
            outputs=prediction_note,
            queue=False,
        )
        apply_btn.click(
            apply_feedback,
            inputs=[apply_choice],
            outputs=apply_note,
            queue=False,
        )
