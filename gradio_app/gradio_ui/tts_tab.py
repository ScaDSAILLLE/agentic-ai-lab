"""Generate and compare speech for the same text on the CPU and GPU workers."""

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
from modules.presentation import date_label
from modules.runs import run_tts
from modules.service import GATEWAY, JOBS, session_key
from modules.speech import TEXT, load_recording


def generate(engine: str, text: str, request: gr.Request):
    text = text.strip() if isinstance(text, str) else ""
    if not 1 <= len(text) <= 500:
        yield "Bitte gib 1 bis 500 Zeichen ein.", gr.skip(), gr.skip()
        return
    name = "Sopro" if engine == "sopro" else "OmniVoice"
    job = JOBS.begin(session_key(request))
    try:
        yield f"{name} wird geprüft …", gr.update(value=None, visible=False), None
        if not (GATEWAY.status().get(engine) or {}).get("ok"):
            message = f"{name} ist auf dem Workshop-Rechner gerade nicht verfügbar."
            if engine == "omnivoice":
                message += " Bitte die Workshop-Leitung, den Worker auf dem Host zu starten. Danach hier erneut generieren."
            yield message, gr.skip(), None
            return
        yield f"{name} erzeugt Audio …", gr.skip(), None
        result = run_tts(text, "stream" if engine == "sopro" else "batch", [engine], job).get(engine) or {}
        path = result.get("audio_path")
        if not path or result.get("error"):
            yield f"{name} konnte keine Audiodatei liefern. Versuche es erneut.", gr.skip(), None
            return
        wav = Path(path)
        try:
            audio = wav.read_bytes()
        finally:
            wav.unlink(missing_ok=True)
        metrics = {key: result.get(key) for key in ("first_audio_ms", "synthesis_ms", "rtf", "audio_s")}
        yield f"{name}: Datei fertig.", gr.update(value=audio, visible=True), {"text": text, "metrics": metrics}
    except (GatewayError, OSError):
        yield f"{name}: Messung nicht verfügbar oder unterbrochen.", gr.skip(), None
    finally:
        JOBS.end(job)


def generate_sopro(text: str, request: gr.Request):
    yield from generate("sopro", text, request)


def generate_omni(text: str, request: gr.Request):
    yield from generate("omnivoice", text, request)


def live_results(sopro: dict | None, omni: dict | None):
    pairs = {key: row for key, row in (("sopro-stream", sopro), ("omni", omni)) if row}
    metrics = {key: row["metrics"] for key, row in pairs.items()}
    if sopro and omni and sopro["text"] != omni["text"]:
        return (table_update(TTS_HEADERS, speech_table(metrics)), gr.update(value=None, visible=False),
                "Die beiden Dateien stammen aus unterschiedlichen Texten. Erzeuge beide nochmals mit identischem Text für einen direkten Vergleich.")
    plot = speech_plot(metrics)
    note = "Zum Vergleichen erzeuge beide Varianten mit demselben Text." if len(pairs) == 1 else ""
    if sopro and omni:
        note = "Vergleiche, wann der erste Block am Worker fertig war und wann die gesamte Datei fertig war. Höre beide Dateien an: Klang und Verständlichkeit sind in den Zeitwerten nicht erfasst."
    return table_update(TTS_HEADERS, speech_table(metrics)), gr.update(value=plot, visible=plot is not None), note


def recorded():
    date, rows = load_recording(Path(SPEECH_RECORDING_DIR)) if SPEECH_RECORDING_DIR else ("", {})
    status = f"Aufzeichnung vom {date_label(date)}" if rows else "Keine freigegebene Sprachaufzeichnung verfügbar."
    return (status, table_update(TTS_HEADERS, speech_table(rows)), speech_observation(rows) if rows else "",
            *(gr.update(value=rows[key]["audio"], visible=True) if key in rows else gr.update(value=None, visible=False)
              for key in SPEECH_LABELS))


def build_tts_tab() -> None:
    with gr.Tab("Sprachausgabe", id="speech"):
        sopro = gr.State()
        omni = gr.State()
        with gr.Column(elem_classes=["lab-section"]):
            intro("Moderne Sprachausgabe auf CPU und GPU",
                  "Sopro v2 Turbo ist ein kompaktes Modell für lokale Sprachausgabe auf der CPU. OmniVoice erzeugt mehrsprachige Sprachausgabe mit einem Diffusionsmodell und nutzt hier die GPU. Beide erhalten denselben Text und dieselbe vorbereitete Stimmreferenz. Vergleiche, wie schnell die Ausgabe bereitsteht und wie verständlich sie klingt.")
            text = gr.Textbox(value=TEXT, label="Text für beide Modelle", lines=3, max_length=500,
                              info="Bis zu 500 Zeichen. Für einen direkten Vergleich den Text zwischen den Aufrufen nicht ändern.")
            with gr.Row():
                sopro_button = primary("Mit Sopro generieren")
                omni_button = primary("Mit OmniVoice generieren")
            gr.Markdown("Ein Live-Job zur Zeit, bis zu fünf weitere warten. Die Player zeigen fertige WAV-Dateien.", elem_classes=["lab-note"])
            with gr.Row():
                with gr.Column(min_width=245):
                    gr.Markdown("#### Sopro · CPU")
                    sopro_status = gr.Markdown("Bereit für eine Anfrage.", elem_classes=["lab-note"])
                    sopro_audio = gr.Audio(label="Sopro", visible=False, interactive=False, buttons=["download"])
                with gr.Column(min_width=245):
                    gr.Markdown("#### OmniVoice · GPU")
                    omni_status = gr.Markdown("Bereit für eine Anfrage.", elem_classes=["lab-note"])
                    omni_audio = gr.Audio(label="OmniVoice", visible=False, interactive=False, buttons=["download"])
            measurement = table()
            plot = gr.Plot(visible=False, show_label=False, buttons=[])
            note = gr.Markdown(elem_classes=["lab-note"])
            gr.Markdown("**Messwerte lesen:** Die Raute zeigt den ersten Audioblock am Worker, das Balkenende die fertige Synthese. Ein RTF von 0,5 heißt: Zehn Sekunden Audio brauchen fünf Sekunden Rechenzeit. Wartezeit in der Gradio-Queue und hörbarer Wiedergabestart sind darin nicht enthalten. Achte beim Hören auf Zahlen, Kürzel und Satzmelodie.", elem_classes=["lab-note"])

            if SPEECH_RECORDING_DIR:
                with gr.Accordion("Aufzeichnung: Sopro als Datei und in Blöcken", open=False):
                    gr.Markdown("Hier ist der Text fest. Der Vergleich zeigt, wie derselbe Worker einmal erst die ganze Datei und einmal schon erste Blöcke liefert.")
                    record = gr.Button("Aufzeichnung öffnen", size="sm")
                    record_status = gr.Markdown()
                    record_table = table()
                    record_note = gr.Markdown()
                    with gr.Row():
                        record_audio = [gr.Audio(label=label, visible=False, interactive=False, buttons=[]) for label in SPEECH_LABELS.values()]
                    record.click(recorded, outputs=[record_status, record_table, record_note, *record_audio], **READ_EVENT)

        context(
            "**Sopro v2 Turbo (120 Mio. Parameter):** Ein kleiner Transformer erzeugt nacheinander Bausteine für den gesprochenen Inhalt. Eine zweite Stufe (Flow Matching) berechnet daraus, wie die Stimme über die Zeit klingen soll; ein Vocoder wandelt diese Darstellung in hörbares Audio um. Der Streaming-Pfad liefert kurze Blöcke. So kann die Ausgabe schon beginnen, während die CPU den Rest berechnet.\n\n"
            "**OmniVoice:** Das Diffusions-Sprachmodell füllt zunächst unbekannte Audio-Tokens in mehreren Durchgängen. Dabei kann es viele Positionen gemeinsam berechnen und die parallele Leistung der GPU nutzen. Mehr Durchgänge können die Qualität verbessern, kosten aber Rechenzeit. Das Projekt gibt Unterstützung für über 600 Sprachen an. Der Worker hier liefert am Ende eine Datei. Die Hörprobe vergleicht die beiden Setups; sie misst nicht den Einfluss der Hardware allein.",
            "Gute lokale Sprachausgabe ist heute auch ohne dedizierte GPU möglich. Wähle Modell und Einstellungen nach Hardware, Sprache und gewünschter Qualität. Prüfe mit eigenen Texten, ob Aussprache und Klang passen und ob die Rechen- und Wartezeit für deinen Einsatz akzeptabel ist.",
            "- [Sopro v2: Architektur und Messungen](https://research.haloneuro.ai/posts/sopro-v2) · CPU, Streaming und Modellaufbau.\n"
            "- [OmniVoice-Paper](https://arxiv.org/abs/2604.00688) · Diffusion auf Audio-Tokens und mehrsprachige Sprachsynthese.\n"
            "- [OmniVoice-Projekt](https://github.com/k2-fsa/OmniVoice) · Beispiele und Inferenzparameter.",
        )

        sopro_button.click(generate_sopro, [text], [sopro_status, sopro_audio, sopro], **LIVE_EVENT)
        omni_button.click(generate_omni, [text], [omni_status, omni_audio, omni], **LIVE_EVENT)
        gr.on([sopro.change, omni.change], live_results, [sopro, omni], [measurement, plot, note],
              trigger_mode="always_last", **READ_EVENT)
