"""An audible, controlled comparison of file delivery and streaming."""

from __future__ import annotations

from pathlib import Path

import gradio as gr

from config import SPEECH_RECORDING_DIR
from gradio_ui.station import LIVE_EVENT, READ_EVENT, context, intro, primary, table, table_update
from modules.comparisons import (
    SPEECH_LABELS,
    TTS_HEADERS,
    speech_observation,
    speech_plot,
    speech_table,
)
from modules.gateway import GatewayError
from modules.presentation import date_label, number
from modules.service import JOBS, session_key
from modules.speech import TEXT, load_recording, speech_runs


def _result(status: str, results: dict, prediction: str):
    plot = speech_plot(results)
    rows = speech_table(results)
    observation = speech_observation(results) if results else ""
    if prediction and all(results.get(key) and not results[key].get("error") for key in ("sopro-stream", "sopro-file")):
        expectation = {"both": "Streaming führt bei beiden Zeiten", "first": "Streaming führt nur beim ersten Block", "neither": "Streaming führt bei keiner der beiden Zeiten"}
        if prediction in expectation:
            observation = f"Dein Tipp: {expectation[prediction]}. {observation}"
    values = [results.get(key, {}).get("audio") or results.get(key, {}).get("audio_path") for key in SPEECH_LABELS]
    audio = [gr.update(value=value, visible=bool(value)) for value in values]
    public = {key: {k: v for k, v in row.items() if k not in {"audio_path", "audio"}} for key, row in results.items()}
    return (status, gr.update(visible=True), gr.update(value=plot, visible=plot is not None),
            table_update(TTS_HEADERS, rows), observation, *audio, public, _timing_details(results))


def recorded(prediction: str):
    date, rows = load_recording(Path(SPEECH_RECORDING_DIR)) if SPEECH_RECORDING_DIR else ("", {})
    if rows:
        return _result(f"Aufzeichnung · {date_label(date)}", rows, prediction)
    return _result("Keine freigegebene Sprachaufzeichnung verfügbar.", {}, prediction)


def measure(prediction: str, request: gr.Request):
    job = JOBS.begin(session_key(request))
    results = {}
    try:
        yield _result("Worker werden geprüft …", results, prediction)
        for key, row in speech_runs(job):
            if row is None:
                yield _result(f"Messung läuft: {SPEECH_LABELS[key]} …", results, prediction)
            else:
                results[key] = row
        if not any(not row.get("error") for row in results.values()) and SPEECH_RECORDING_DIR:
            date, recording = load_recording(Path(SPEECH_RECORDING_DIR))
            if recording:
                yield _result(f"Worker nicht verfügbar · Aufzeichnung vom {date_label(date)}", recording, prediction)
                return
        status = "Live-Vergleich abgeschlossen." if any(not row.get("error") for row in results.values()) else "Beide Worker sind gerade nicht für eine Messung verfügbar."
        if any(row.get("error") for row in results.values()) and any(not row.get("error") for row in results.values()):
            status = "Live-Vergleich abgeschlossen; mindestens eine Variante fehlt."
        yield _result(status, results, prediction)
    except GatewayError:
        date, recording = load_recording(Path(SPEECH_RECORDING_DIR)) if SPEECH_RECORDING_DIR and not results else ("", {})
        yield (_result(f"Live nicht verfügbar · Aufzeichnung vom {date_label(date)}", recording, prediction)
               if recording else _result("Live-Messung nicht verfügbar oder unterbrochen.", results, prediction))
    finally:
        JOBS.end(job)


def transfer_feedback(state: dict, choice: str) -> str:
    if not choice:
        return ""
    reply = ("So passt die Kennzahl zur Aufgabe: Für die wartende Person zählt der erste hörbare Ton, für den fertigen Clip die gesamte Synthese."
             if choice == "split" else "Ein früher Audioblock hilft der wartenden Person. Wenn du eine fertige Datei brauchst, zählt dagegen, wann der letzte Block fertig ist.")
    if not state:
        return reply + " Ohne Worker lassen sich diese Zeiten hier nicht messen."
    return f"{reply}\n\n{speech_observation(state)}"


def _timing_details(results: dict) -> str:
    details = [f"- {SPEECH_LABELS[key]}: {number(item.get('adapter_first_ms'))} ms" for key, item in results.items()
               if item.get("adapter_first_ms") is not None]
    return "\n".join(details) if details else "Kein Zeitwert am Gradio-Adapter vorhanden."


def build_tts_tab() -> None:
    with gr.Tab("Sprachausgabe", id="speech"):
        state = gr.State({})
        with gr.Column(elem_classes=["lab-section"]):
            intro("Unterwegs: Wie schnell fängt dein Assistent an zu sprechen?",
                  "Du hast auf dem Weg zum Bahnhof beide Hände voll und fragst nach deiner Verbindung. Wir vergleichen dieselbe Ansage zweimal mit Sopro: als fertige Datei und in Blöcken. Ist OmniVoice erreichbar, kommt seine Dateiausgabe als dritter Messpunkt dazu.")
            prediction = gr.Radio([("Bei beidem", "both"), ("Nur beim ersten Block", "first"), ("Bei keinem von beidem", "neither")],
                                  value=None, label="Wo erwartest du einen Vorteil durch Streaming: erster Audioblock, vollständige Synthese oder beides?")
            with gr.Row():
                start = primary("Ansage messen")
                record = gr.Button("Aufzeichnung öffnen", size="sm", elem_classes=["lab-action"], visible=bool(SPEECH_RECORDING_DIR))
            status = gr.Markdown("Achte darauf, ob der erste Block und das Ende der Synthese bei derselben Variante früher liegen.", elem_classes=["lab-note"])

        with gr.Column(visible=False, elem_classes=["lab-section"]) as result:
            gr.Markdown("### Erster Audioblock und fertige Ansage")
            plot = gr.Plot(visible=False, show_label=False, buttons=[])
            rows = table()
            observation = gr.Markdown()
            gr.Markdown("Raute: erster Audioblock am Worker · Balkenende: Synthese fertig. **RTF** = Synthesezeit ÷ Audiodauer. Die Player geben fertige Dateien aus; Live-Wiedergabe ist hier nicht verfügbar.", elem_classes=["lab-note"])
            with gr.Row():
                audio = [gr.Audio(label=label, visible=False, interactive=False, buttons=[], min_width=220) for label in SPEECH_LABELS.values()]
            with gr.Accordion("Ansagetext und Messpunkte", open=False):
                gr.Markdown(f"> {TEXT}\n\nDie Tabelle misst ab Synthesestart am Worker. Die folgenden Werte messen vom Request bis zum ersten empfangenen Block am Gradio-Adapter. Browser-Empfang und hörbarer Wiedergabestart werden hier nicht gemessen.")
                timing = gr.Markdown()
            gr.Markdown("**Hörprobe:** Werden „18:25 Uhr“ und „S3“ verständlich ausgesprochen?", elem_classes=["lab-note"])
            decision = gr.Radio([("Fürs Gespräch den Sprachbeginn, für den Clip die Gesamtzeit vergleichen", "split"),
                                 ("Für Gespräch und Clip nur die Zeit bis zum ersten Block vergleichen", "first")], value=None,
                                label="Einmal wartest du auf eine Antwort, einmal exportierst du einen Clip. Was misst du jeweils?")
            feedback = gr.Markdown()

        context(
            "Sopro kann einen Audioblock liefern, während es den Rest noch berechnet. Im Dateimodus wartet der Worker auf die vollständige Ausgabe. Derselbe Sopro-Worker mit identischem Text und Referenz hält Modell, Stimme und Hardware konstant. OmniVoice auf der GPU ist ein Praxisvergleich mit anderer Engine und Hardware; seine Werte isolieren den Einfluss des Auslieferungsmodus nicht.",
            "Optimier zuerst die Wartezeit, die Menschen tatsächlich bemerken: Gesprächsbeginn oder fertige Datei. Prüfe Zahlen und Kürzel zusätzlich per Hörprobe.",
            "- [Sopro](https://github.com/samuel-vitorino/sopro) · Streaming, Modell und Referenzaudio.\n"
            "- [OmniVoice](https://github.com/k2-fsa/OmniVoice) · Modell, Projekt und Voice-Cloning-Pfad.\n"
            "- [Gradio Audio-Streaming](https://gradio.app/guides/streaming-outputs) · Transport und Player-Puffer.",
        )

        outputs = [status, result, plot, rows, observation, *audio, state, timing]
        start.click(measure, [prediction], outputs, **LIVE_EVENT)
        record.click(recorded, [prediction], outputs, **READ_EVENT)
        gr.on([decision.input, state.change], transfer_feedback, [state, decision], feedback,
              trigger_mode="always_last", **READ_EVENT)
