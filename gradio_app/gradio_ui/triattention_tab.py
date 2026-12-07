"""TriAttention tab: prediction, prepared comparison, live run, transfer."""

from __future__ import annotations

import contextlib
from collections.abc import Iterator

import gradio as gr

from modules.feedback import kv_apply, kv_prediction
from modules.gateway import GatewayError, JobStopped
from modules.presentation import (
    KV_COLUMNS,
    date_label,
    kv_answer_text,
    kv_plot,
    kv_reading,
    kv_rows,
    kv_source,
    select_run,
)
from modules.runs import run_kv
from modules.service import GATEWAY, JOBS, session_key

TASK_CHOICES = [
    ("AIME25 · kurze Kontrolle", "aime25-01"),
    ("AIME25 · lange Generierung", "aime25-11"),
]
PREDICTION_CHOICES = [
    ("Lange Aufgabe: Dort greift das Budget zuerst.", "long"),
    ("Kurze Kontrolle: Dort greift das Budget zuerst.", "short"),
]
APPLY_CHOICES = [
    ("2.048 wählen und die lange Aufgabe mit größerem Ausgabelimit wiederholen.", "2048"),
    ("Full Attention wählen, weil keine Eviction nötig ist.", "full"),
    ("Zuerst 3.072 lokal nachmessen.", "3072"),
    ("Ohne vollständige Antwort noch keine Budgetentscheidung treffen.", "open"),
]
PAPER = """
### Paper-Vergleich

| Konfiguration | AIME25-Trefferquote | Durchsatz |
|---|---:|---:|
| TriAttention · 3.072 KV-Tokens | 40,8 % | 2,5× gegenüber Full Attention bei gleicher Trefferquote |
| TriAttention · 2.048 KV-Tokens | 32,9 % | — |

Die Paper-Werte sind keine lokale Einzelantwort und keine Messung dieser Workstation.
Lokal liegen in diesem Paket Full Attention und TriAttention 2.048 vor. Ein lokaler
3.072-Lauf fehlt; er wird nicht durch eine Paper-Zahl ersetzt.

**Paper-Übung:** Welches Budget würdest du als Erstes lokal prüfen und warum?
Beginne mit 3.072, wenn du den Übergang zwischen 2.048 und Full Attention eingrenzen
willst; prüfe danach, ob die Endantwort bei gleicher Aufgabe vollständig bleibt.
"""

INTRO = """
Beim Generieren speichert ein Modell Keys und Values früherer Tokens für spätere
Attention-Schritte. TriAttention schätzt anhand kalibrierter Query-Statistiken und
relativer Tokenpositionen, welche Einträge wichtig bleiben, und kann weniger wichtige
Einträge verwerfen. Am Beispiel von Qwen3-8B prüfen wir, was ein kleineres Budget
spart und ob die Antwort korrekt bleibt.

[Paper von Mao et al.](https://arxiv.org/abs/2604.04921) · Erklärt die Methode und
die veröffentlichten AIME25-Werte. [TriAttention-Repository](https://github.com/WeianMao/triattention) ·
Enthält Implementierung und Ergebnistabellen. [Projektseite](https://weianmao.github.io/tri-attention-project-page/) ·
Vertiefung der Methode.
"""


def _empty_plot():
    return kv_plot(None, "aime25-11")


def _status(data: dict | None, run: dict | None) -> str:
    parts = []
    if data:
        live = data.get("live") or {}
        parts.append(
            f"**Live:** {live.get('label', 'TriAttention')} · "
            f"{live.get('detail', 'nicht verfügbar')}"
        )
    if run:
        mode = "Testvorschau" if run.get("kind") == "preview" else "Aufzeichnung"
        parts.append(
            f"**{mode}:** {run.get('title', 'Messung')} · "
            f"{date_label(run.get('created_at'))}"
        )
        if run.get("reference_eligible") is False:
            parts.append(
                "**Hinweis:** keine vollständige Referenz; mindestens eine Variante "
                "hat das Ausgabelimit erreicht."
            )
    if not parts:
        parts.append("**Live-Status:** noch nicht geprüft.")
    return "\n\n".join(parts)


def _view(run: dict | None, task_id: str, prediction: str, data: dict | None) -> tuple:
    return (
        _status(data, run),
        kv_prediction(task_id, prediction, run),
        kv_rows(run, task_id),
        kv_plot(run, task_id),
        kv_reading(run, task_id),
        kv_answer_text(run, task_id),
        kv_source(run, data),
    )


def load_prepared(task_id: str, prediction: str):
    try:
        data = GATEWAY.kv_data(task_id)
    except GatewayError as error:
        return (
            f"**Fehler:** {error}",
            kv_prediction(task_id, prediction, None),
            [],
            _empty_plot(),
            "Keine Messung geladen.",
            "Keine Messung geladen.",
            "Gateway nicht erreichbar.",
        )
    run = select_run(data)
    return _view(run, task_id, prediction, data)


def _partial_run(data: dict, task_id: str) -> dict:
    return {
        "kind": "measurement",
        "origin": "live",
        "title": "Live-Messung · TriAttention",
        "created_at": None,
        "reference_eligible": None,
        "tasks": data.get("tasks", []),
        "variants": data.get("variants", []),
        "results": {task_id: {}},
        "series": {task_id: {}},
        "source": data.get("live") or {},
    }


def live_run(task_id: str, prediction: str, request: gr.Request) -> Iterator[tuple]:
    session = session_key(request)
    job = JOBS.begin(session)
    try:
        try:
            data = GATEWAY.kv_data(task_id)
        except GatewayError as error:
            yield (
                f"**Fehler:** {error}",
                kv_prediction(task_id, prediction, None),
                [],
                _empty_plot(),
                "Keine Messung geladen.",
                "Keine Messung geladen.",
                "Gateway nicht erreichbar.",
            )
            return
        partial = _partial_run(data, task_id)
        yield (
            _status(data, None) + "\n\n**Lauf:** wird vorbereitet …",
            kv_prediction(task_id, prediction, partial),
            kv_rows(partial, task_id),
            kv_plot(partial, task_id),
            "Full Attention und TriAttention werden nacheinander gemessen.",
            "Noch keine Antwort.",
            kv_source(None, data),
        )
        for event in run_kv(task_id, job):
            kind = event.get("kind")
            if kind == "queue":
                note = event.get("text", "In der Warteschlange.")
                yield (
                    _status(data, None) + f"\n\n**Lauf:** {note}",
                    kv_prediction(task_id, prediction, partial if "partial" in locals() else None),
                    kv_rows(partial, task_id),
                    kv_plot(partial, task_id),
                    "Der Lauf wartet auf den freien Ausführungsplatz.",
                    "Noch keine Antwort.",
                    kv_source(None, data),
                )
            elif kind in ("started", "status"):
                note = event.get("text", "Lauf aktiv.")
                yield (
                    _status(data, None) + f"\n\n**Lauf:** {note}",
                    kv_prediction(task_id, prediction, partial if "partial" in locals() else None),
                    kv_rows(partial, task_id),
                    kv_plot(partial, task_id),
                    "Messung läuft.",
                    "Noch keine Antwort.",
                    kv_source(None, data),
                )
            elif kind == "variant_start":
                yield (
                    _status(data, None)
                    + f"\n\n**Lauf:** {event.get('label', 'Variante')} läuft …",
                    kv_prediction(task_id, prediction, partial if "partial" in locals() else None),
                    kv_rows(partial, task_id),
                    kv_plot(partial, task_id),
                    "Messung läuft.",
                    "Noch keine Antwort.",
                    kv_source(None, data),
                )
            elif kind == "variant_result":
                result = event.get("result") or {}
                variant_id = event.get("variant_id") or result.get("variant_id")
                partial["results"][task_id][variant_id] = result
                partial["series"][task_id][variant_id] = result.get("series") or {}
                yield (
                    _status(data, None)
                    + f"\n\n**Lauf:** {variant_id} abgeschlossen.",
                    kv_prediction(task_id, prediction, partial if "partial" in locals() else None),
                    kv_rows(partial, task_id),
                    kv_plot(partial, task_id),
                    kv_reading(partial, task_id),
                    kv_answer_text(partial, task_id),
                    kv_source(None, data),
                )
            elif kind == "run":
                final = event.get("run") or partial
                yield _view(final, task_id, prediction, data)
    except JobStopped:
        yield (
            "**Status:** Lauf gestoppt. Der Gateway-Prozess kann bis zum nächsten "
            "Messpunkt weiterlaufen; die Aufzeichnung bleibt lesbar.",
            kv_prediction(task_id, prediction, partial if "partial" in locals() else None),
            [],
            _empty_plot(),
            "Der Lauf wurde auf der Client-Seite getrennt.",
            "Keine neue Antwort.",
            "Stopp angefordert.",
        )
    except GatewayError as error:
        yield (
            f"**Fehler:** {error}",
            kv_prediction(task_id, prediction, partial if "partial" in locals() else None),
            [],
            _empty_plot(),
            "Keine vollständige Messung.",
            "Keine neue Antwort.",
            "Der Lauf konnte nicht abgeschlossen werden.",
        )
    finally:
        JOBS.end(job)


def stop_run(request: gr.Request, task_id: str):
    if JOBS.stop(session_key(request)):
        return "**Stopp angefordert.** Der aktuelle Gradio-Lauf wird getrennt."
    return "**Kein aktiver Lauf** in dieser Sitzung."


def update_prediction(task_id: str, prediction: str):
    run = None
    with contextlib.suppress(GatewayError):
        run = select_run(GATEWAY.kv_data(task_id))
    return kv_prediction(task_id, prediction, run)


def apply_feedback(choice: str, task_id: str):
    data = None
    with contextlib.suppress(GatewayError):
        data = GATEWAY.kv_data(task_id)
    run = select_run(data or {})
    return kv_apply(choice, run, task_id)


def build_triattention_tab() -> None:
    with gr.Tab("TriAttention"):
        with gr.Column(elem_classes=["lab-question"]):
            gr.Markdown("### Welches KV-Budget reicht für diese Aufgabe?")
            gr.Markdown(INTRO, elem_classes=["lab-intro"])

        prediction = gr.Radio(
            choices=PREDICTION_CHOICES,
            value="long",
            label="Vorhersage",
        )
        task = gr.Radio(
            choices=TASK_CHOICES,
            value="aime25-11",
            label="Aufgabe",
        )
        with gr.Row():
            load_btn = gr.Button(
                "Läufe vergleichen", variant="secondary", scale=2
            )
            live_btn = gr.Button(
                "Live-Lauf starten", variant="primary", scale=2
            )
            stop_btn = gr.Button("Stoppen", variant="secondary", scale=1)
        prediction_note = gr.Markdown(
            value=kv_prediction("aime25-11", "long")
        )
        stop_note = gr.Markdown(
            value="Kein aktiver Lauf.",
            elem_classes=["lab-note"],
        )

        gr.Markdown("### Startstatus und Laufzeit")
        status = gr.Markdown(
            value="**Startstatus:** noch nicht geladen. Wähle „Läufe vergleichen“ "
            "oder starte einen Live-Lauf.",
            elem_classes=["lab-status"],
        )
        table = gr.Dataframe(
            headers=KV_COLUMNS,
            value=[],
            datatype="str",
            type="array",
            interactive=False,
            wrap=True,
            max_height=340,
            max_chars=110,
            column_widths=["17%", "8%", "8%", "8%", "9%", "9%", "9%", "12%", "20%"],
            elem_classes=["lab-result"],
        )
        plot = gr.LinePlot(
            value=_empty_plot(),
            x="Generierte Tokens",
            y="KV-Einträge",
            color="Reihe",
            title="Gehaltene KV-Einträge über den generierten Tokens",
            x_title="Generierte Tokens",
            y_title="Gehaltene KV-Einträge",
            color_map={
                "Full Attention": "#0074ac",
                "TriAttention · 2.048": "#71bd56",
                "Budget 2.048": "#8b9aa3",
            },
            height=310,
            caption=(
                "Einheit: KV-Einträge. Budget = Obergrenze einschließlich Prompt. "
                "Die X-Position der Evictions ist aus dem Scheduler-Schritt abgeleitet; "
                "exakte Prompt-/Ausgabetokens stehen in der Tabelle. 3.072 ist lokal "
                "nicht gemessen."
            ),
        )
        gr.Markdown(
            "Die Kurve zeigt die tatsächlich gehaltenen Einträge; die Tabelle "
            "bleibt die exakte Quelle. Eine Eviction ist keine Aussage über die "
            "Antwortqualität.",
            elem_classes=["lab-note"],
        )
        reading = gr.Markdown(
            value="Lade eine Aufzeichnung oder starte einen Live-Lauf."
        )
        with gr.Accordion("Referenzantwort und Endantworten", open=False):
            answer = gr.Markdown(value="Noch keine Messung geladen.")
        with gr.Accordion("Quellen, Messbedingungen und Logauszug", open=False):
            source = gr.Markdown(value="Noch keine Quelle geladen.")
            gr.Markdown(
                "Ein separater Log-Stream wird vom Gateway nicht ausgeliefert. "
                "Die Messquelle und die Zählweise stehen in den Metadaten; "
                "die Event-Tabelle ist der belegte Eviction-Auszug."
            )
        with gr.Accordion("Paper-Vergleich", open=False):
            gr.Markdown(PAPER)

        gr.Markdown("### Anwenden")
        gr.Markdown(
            "Für eine längere Analyse soll die Antwort korrekt bleiben. Welches "
            "Budget würdest du mit diesen Daten wählen, und welche zweite Aufgabe "
            "wäre dein nächster Test?"
        )
        apply_choice = gr.Radio(choices=APPLY_CHOICES, label="Deine Entscheidung")
        apply_btn = gr.Button("Entscheidung prüfen", variant="secondary")
        apply_note = gr.Markdown(value="Wähle eine Entscheidung und prüfe sie.")

        load_btn.click(
            load_prepared,
            inputs=[task, prediction],
            outputs=[status, prediction_note, table, plot, reading, answer, source],
            queue=False,
        )
        live_btn.click(
            live_run,
            inputs=[task, prediction],
            outputs=[status, prediction_note, table, plot, reading, answer, source],
            concurrency_limit=1,
        )
        stop_btn.click(
            stop_run,
            inputs=[task],
            outputs=stop_note,
            queue=False,
        )
        prediction.change(
            update_prediction,
            inputs=[task, prediction],
            outputs=prediction_note,
            queue=False,
        )
        task.change(
            update_prediction,
            inputs=[task, prediction],
            outputs=prediction_note,
            queue=False,
        )
        apply_btn.click(
            apply_feedback,
            inputs=[apply_choice, task],
            outputs=apply_note,
            queue=False,
        )
