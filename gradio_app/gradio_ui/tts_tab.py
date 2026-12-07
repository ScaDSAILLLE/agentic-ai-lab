"""Speech tab: first audio block versus complete synthesis."""

from __future__ import annotations

from collections.abc import Iterator

import gradio as gr

from modules.feedback import tts_apply, tts_prediction
from modules.gateway import GatewayError, JobStopped
from modules.presentation import (
    TTS_COLUMNS,
    tts_reading,
    tts_rows,
    tts_source,
)
from modules.runs import run_tts
from modules.service import GATEWAY, JOBS, session_key

TEXTS = {
    "short": "Die Warnmeldung wurde geprüft. Die Leitstelle hat deine Rückfrage notiert.",
    "long": (
        "Die Leitstelle meldet um 17:45 Uhr eine Abweichung im Abschnitt 12. "
        "Sensor B zeigt 23,7 Grad. Die CPU-Auslastung ist auf 64 Prozent gestiegen. "
        "Bitte prüfe zuerst das Schichtjournal. Falls dort kein Eintrag steht, "
        "rufe die Bereitschaft an und gib die Prüfziffer 4060 an."
    ),
}
PREDICTION_CHOICES = [
    ("Sopro liefert den ersten Block zuerst.", "sopro"),
    ("OmniVoice liefert den ersten Block zuerst.", "omni"),
    ("Ich erwarte keinen klaren Unterschied.", "same"),
]
APPLY_CHOICES = [
    ("Für die wartende Person streamen; für die Datei den Batch-Pfad wählen.", "both"),
    ("Immer Streaming, weil der erste Block zählt.", "stream"),
    ("Immer Datei, weil die vollständige Synthese zählt.", "batch"),
]
INTRO = """
Sopro v2 Turbo erzeugt auf diesem Host Audio auf der CPU und kann erste Blöcke
während der Synthese liefern. OmniVoice erzeugt hier auf der GPU eine vollständige
Ausgabe. Mit demselben Text und derselben vorbereiteten Stimme untersuchen wir,
wann Audio verfügbar ist und wie lange die Synthese insgesamt dauert.

[Sopro](https://github.com/samuel-vitorino/sopro) · Quelle für Streaming und
Referenzstimme. [OmniVoice](https://github.com/k2-fsa/OmniVoice) · Modell und
Voice-Cloning-Pfad. RTF = Synthesezeit geteilt durch Audiodauer.
"""


def _status(data: dict | None) -> str:
    if not data:
        return "**Worker-Status:** noch nicht geprüft."
    lines = []
    for name, label in (("sopro", "Sopro"), ("omnivoice", "OmniVoice")):
        item = data.get(name) or {}
        state = "bereit" if item.get("ok") else "nicht erreichbar"
        lines.append(f"**{label}:** {state} · {item.get('detail', '—')}")
    return "\n\n".join(lines)


def load_workers():
    try:
        data = GATEWAY.status()
    except GatewayError as error:
        return (
            f"**Fehler:** {error}",
            [],
            "Keine Worker-Messung geladen.",
            "Gateway nicht erreichbar.",
            None,
            None,
        )
    return (
        _status(data),
        [],
        "Wähle eine Engine oder beide und starte die Durchsage.",
        tts_source(data, "Noch keine Messung."),
        None,
        None,
    )


def measure(
    text: str,
    prediction: str,
    sopro_mode: str,
    engine_choice: str,
    request: gr.Request,
) -> Iterator[tuple]:
    session = session_key(request)
    job = JOBS.begin(session)
    try:
        try:
            data = GATEWAY.status()
        except GatewayError as error:
            yield (
                f"**Fehler:** {error}",
                [],
                "Keine Messung.",
                "Gateway nicht erreichbar.",
                None,
                None,
            )
            return
        chosen = (
            ["sopro", "omnivoice"]
            if engine_choice == "both"
            else [engine_choice]
        )
        yield (
            _status(data) + "\n\n**Messung:** Durchsage wird gestartet …",
            [],
            tts_prediction(prediction),
            tts_source(data, "Gradio wartet auf die Worker."),
            None,
            None,
        )
        results = run_tts(text, sopro_mode, chosen, job)
        for name, result in results.items():
            if result.get("error") and not (data.get(name) or {}).get("ok"):
                result["error"] = (data.get(name) or {}).get("detail") or result["error"]
        table = tts_rows(results)
        reading = tts_reading(results)
        reading += "\n\n" + tts_prediction(prediction, results)
        yield (
            _status(data) + "\n\n**Messung:** abgeschlossen.",
            table,
            reading,
            tts_source(
                data,
                "Gradio-Adapter: erster Block im Worker; Browser-Empfang und "
                "Wiedergabestart werden in dieser Fassung nicht live gemessen.",
            ),
            results.get("sopro", {}).get("audio_path"),
            results.get("omnivoice", {}).get("audio_path"),
        )
    except JobStopped:
        yield (
            "**Status:** Messung gestoppt.",
            [],
            "Die Messung wurde auf der Client-Seite getrennt. Bereits erzeugte "
            "Audios sind nicht Bestandteil dieser Antwort.",
            "Stopp angefordert.",
            None,
            None,
        )
    except GatewayError as error:
        yield (
            f"**Fehler:** {error}",
            [],
            "Keine vollständige Messung.",
            "Der Worker-Aufruf ist fehlgeschlagen.",
            None,
            None,
        )
    finally:
        JOBS.end(job)


def stop_run(request: gr.Request):
    if JOBS.stop(session_key(request)):
        return "**Stopp angefordert.** Die aktuelle Sprachmessung wird getrennt."
    return "**Kein aktiver Lauf** in dieser Sitzung."


def update_text(preset: str):
    return TEXTS.get(preset, TEXTS["long"])


def update_prediction(prediction: str):
    return tts_prediction(prediction)


def apply_feedback(choice: str):
    return tts_apply(choice)


def build_tts_tab() -> None:
    with gr.Tab("Sprachausgabe"):
        with gr.Column(elem_classes=["lab-question"]):
            gr.Markdown("### Was hört man zuerst, und wann ist der ganze Satz fertig?")
            gr.Markdown(INTRO, elem_classes=["lab-intro"])

        prediction = gr.Radio(
            choices=PREDICTION_CHOICES,
            value="sopro",
            label="Vorhersage",
        )
        preset = gr.Radio(
            choices=[
                ("Kurze Bestätigung", "short"),
                ("Lange Durchsage mit Uhrzeit, Zahl und Kürzel", "long"),
            ],
            value="long",
            label="Durchsage",
        )
        gr.Markdown(
            "**Standard:** lange Durchsage · Sopro streamt · beide Engines. "
            "Text und Messoptionen lassen sich unten öffnen.",
            elem_classes=["lab-note"],
        )
        with gr.Row():
            load_btn = gr.Button("Worker-Status laden", variant="secondary")
            run_btn = gr.Button("Durchsage messen", variant="primary")
            stop_btn = gr.Button("Stoppen", variant="secondary")
        with gr.Accordion("Durchsage und Messoptionen anpassen", open=False):
            text = gr.Textbox(
                value=TEXTS["long"],
                label="Text",
                lines=3,
                max_lines=7,
                max_length=500,
            )
            with gr.Row():
                sopro_mode = gr.Radio(
                    choices=[("Sopro streamt", "stream"), ("Sopro als Datei", "batch")],
                    value="stream",
                    label="Sopro-Modus",
                )
                engines = gr.Radio(
                    choices=[
                        ("Beide Engines", "both"),
                        ("Nur Sopro", "sopro"),
                        ("Nur OmniVoice", "omnivoice"),
                    ],
                    value="both",
                    label="Messung",
                )
        prediction_note = gr.Markdown(
            value=tts_prediction("sopro")
        )
        stop_note = gr.Markdown(
            value="Kein aktiver Lauf.",
            elem_classes=["lab-note"],
        )

        gr.Markdown("### Startstatus und Laufzeit")
        status = gr.Markdown(
            value="**Startstatus:** noch nicht geladen. Prüfe den Worker-Status "
            "oder starte eine Durchsage.",
            elem_classes=["lab-status"],
        )
        table = gr.Dataframe(
            headers=TTS_COLUMNS,
            value=[],
            datatype="str",
            type="array",
            interactive=False,
            wrap=True,
            max_height=240,
            max_chars=100,
            column_widths=["12%", "10%", "15%", "15%", "10%", "10%", "28%"],
            elem_classes=["lab-result"],
        )
        reading = gr.Markdown(
            value="Wähle eine Engine oder beide und starte die Durchsage."
        )
        with gr.Row():
            sopro_audio = gr.Audio(
                label="Sopro · fertige Datei",
                type="filepath",
                interactive=False,
                buttons=[],
            )
            omni_audio = gr.Audio(
                label="OmniVoice · fertige Datei",
                type="filepath",
                interactive=False,
                buttons=[],
            )
        gr.Markdown(
            "**Transport:** In dieser ersten Fassung werden fertige WAV-Dateien "
            "ausgegeben. Der erste Block am Worker wird gemessen; Browser-Empfang "
            "und hörbarer Wiedergabestart sind ausdrücklich nicht live gemessen. "
            "Gradio puffert den Transport.",
            elem_classes=["lab-note"],
        )
        with gr.Accordion("Quellen, Messbedingungen und Grenzen", open=False):
            source = gr.Markdown(value="Noch keine Quelle geladen.")

        gr.Markdown("### Anwenden")
        gr.Markdown(
            "Ein Mensch wartet auf eine kurze Bestätigung. Eine zweite Meldung wird "
            "als Datei vorbereitet. Welche Variante wählst du jeweils, und welche "
            "Wartezeit zählt für dich?"
        )
        apply_choice = gr.Radio(choices=APPLY_CHOICES, label="Deine Entscheidung")
        apply_btn = gr.Button("Entscheidung prüfen", variant="secondary")
        apply_note = gr.Markdown(value="Wähle eine Entscheidung und prüfe sie.")

        preset.change(update_text, inputs=[preset], outputs=[text], queue=False)
        prediction.change(
            update_prediction,
            inputs=[prediction],
            outputs=prediction_note,
            queue=False,
        )
        load_btn.click(
            load_workers,
            outputs=[status, table, reading, source, sopro_audio, omni_audio],
            queue=False,
        )
        run_btn.click(
            measure,
            inputs=[text, prediction, sopro_mode, engines],
            outputs=[status, table, reading, source, sopro_audio, omni_audio],
            concurrency_limit=1,
        )
        stop_btn.click(stop_run, outputs=stop_note, queue=False)
        apply_btn.click(
            apply_feedback,
            inputs=[apply_choice],
            outputs=apply_note,
            queue=False,
        )
