"""Compare GPU-only placement with a GPU/host configuration."""

from __future__ import annotations

import gradio as gr

from gradio_ui.station import LIVE_EVENT, READ_EVENT, context, intro, primary, table, table_update
from modules.comparisons import (
    STRATA_HEADERS,
    provenance,
    strata_observation,
    strata_pair,
    strata_table,
)
from modules.gateway import GatewayError
from modules.presentation import short
from modules.runs import run_moe
from modules.service import GATEWAY, JOBS, session_key

STUDY_TASK = "study-notes"
PREDICTIONS = {
    "tight": "Startet, aber mehr Kontext könnte es kippen",
    "load": "Scheitert bereits beim Laden der Gewichte",
    "headroom": "Startet mit Reserven für längere Prompts",
}


def _conditions(run: dict, rows: list[dict]) -> str:
    source = run.get("source") or {}
    conditions = " · ".join(f"{label}: {short(source[key])}" for key, label in (
        ("hardware", "Hardware"), ("engine", "Engine"), ("model", "Modell"),
        ("quantization", "GGUF/Quantisierung"), ("context", "Kontextlimit"),
    ) if source.get(key))
    placement = [short(row.get("placement"), 220) for row in rows if row.get("placement")]
    return "\n\n".join(filter(None, [conditions, *placement,
        "GPU- und Host-Werte können unterschiedliche Größen erfassen, etwa Kartenbelegung und Experten-Cache. Fehlende Werte sind mit „—“ markiert."]))


def load_comparison(prediction: str):
    try:
        data = GATEWAY.moe_data()
    except GatewayError:
        data = {}
    run = data.get("reference") or data.get("recording")
    _, rows = strata_pair(run)
    reflection = ""
    if prediction in PREDICTIONS:
        reflection = ("Deine Vermutung: „" + PREDICTIONS[prediction] + "“ Entscheidend ist, wie viel Speicher "
                      "Gewichte und Laufzeit zusammen brauchen – und wo sie liegen.\n\n")
    if not rows:
        return ("Keine freigegebene lokale Aufzeichnung verfügbar.", gr.update(visible=True),
                table_update(STRATA_HEADERS, []), reflection + "Strata kann Gewichtsteile im Host-RAM halten. Ob das hier für einen erfolgreichen Start reicht, muss ein realer Versuch zeigen.",
                gr.update(visible=False), "", {"rows": []}, "", gr.update(value=None))
    return (provenance(run), gr.update(visible=True), table_update(STRATA_HEADERS, strata_table(rows)),
            reflection + strata_observation(run, rows), gr.update(visible=True), _conditions(run, rows),
            {"rows": rows, "run": run}, "", gr.update(value=None))


def transfer_feedback(state: dict, choice: str) -> str:
    if not state or not choice:
        return ""
    result = state["rows"]
    evidence = strata_observation(state["run"], result) if result else "Eine passende GPU-only-Aufzeichnung fehlt als Ausgangspunkt."
    reply = ("Damit testest du den Engpass: Starte mit derselben GGUF und mehr Kontext und miss Start, Zeit bis zum ersten Token, VRAM und Host-RAM."
             if choice == "repeat" else "Kurze Prompts verraten nicht, ob die Gewichte plus größerer KV-Cache gemeinsam in den Speicher passen. Wiederhole die passenden Startversuche mit mehr Kontext.")
    return f"{reply}\n\n{evidence}"


def live_comparison(request: gr.Request):
    job = JOBS.begin(session_key(request))
    try:
        yield "Lernzettel wird vorbereitet …", table_update(STRATA_HEADERS, []), gr.update(value="", visible=False), ""
        for event in run_moe(STUDY_TASK, job):
            kind = event.get("kind")
            if kind in ("queue", "started", "first"):
                status = {"queue": "Wartet auf den Gateway …", "started": "Strata startet …", "first": "Die ersten Tokens sind da …"}[kind]
                yield status, gr.skip(), gr.skip(), gr.skip()
            elif kind == "run":
                run = event.get("run") or {}
                _, rows = strata_pair(run)
                if not rows:
                    break
                answer = short(rows[0].get("answer"), 1800)
                yield provenance(run), table_update(STRATA_HEADERS, strata_table(rows)), gr.update(value=answer, visible=bool(answer)), _conditions(run, rows)
                return
        yield "Keine vollständige Strata-Messung geliefert.", gr.skip(), gr.skip(), gr.skip()
    except GatewayError:
        yield "Strata-Live-Test nicht verfügbar oder unterbrochen. Die Aufzeichnung oben bleibt bedienbar.", gr.skip(), gr.skip(), gr.skip()
    finally:
        JOBS.end(job)


def build_strata_tab() -> None:
    with gr.Tab("Strata", id="strata"):
        state = gr.State({})
        with gr.Column(elem_classes=["lab-section"]):
            intro("Passt dein lokaler Lernassistent auf eine RTX 3090?",
                  "Du willst aus deinen Notizen Lernzettel erstellen, ohne sie hochzuladen. Wir testen Qwen4-35B-A3B auf einer 3090 mit 24 GiB: einmal mit allen Gewichten auf der GPU, einmal mit Strata und Hauptspeicher.")
            prediction = gr.Radio([(text, key) for key, text in PREDICTIONS.items()], value=None,
                                  label="Dein Tipp für die GPU-only-Probe: Woran würde sie zuerst scheitern?")
            with gr.Row():
                start = primary("Startversuche vergleichen")
            status = gr.Markdown("Schau zuerst: Antwortet das Modell, oder wo scheitert der Lauf?", elem_classes=["lab-note"])

        with gr.Column(visible=False, elem_classes=["lab-section"]) as result:
            gr.Markdown("### Start, Speicher und Antwortzeit")
            rows = table()
            observation = gr.Markdown()
            with gr.Accordion("Messbedingungen und Platzierung", open=False, visible=False) as details:
                conditions = gr.Markdown()
            decision = gr.Radio([("Mit mehr Kontext neu messen: Start, erster Token, GPU- und Host-Speicher", "repeat"),
                                 ("Die Decode-Rate mit kurzen Prompts als Planungswert übernehmen", "reuse")], value=None,
                                label="Der Assistent soll ein ganzes Skript statt einer Seite verarbeiten. Was prüfst du als Nächstes?")
            feedback = gr.Markdown()
            with gr.Accordion("Optional: Lernzettel mit Strata erzeugen", open=False):
                gr.Markdown("Fester Prompt: Erstelle aus WG-Mieten einen Lernzettel zu Median und Mittelwert. Das ist ein neuer Strata-Einzellauf, kein Teil des aufgezeichneten A/B-Vergleichs.")
                live = gr.Button("Lernzettel live erzeugen", size="sm")
                live_status = gr.Markdown("Der Lauf kann auf einen freien Slot warten.", elem_classes=["lab-note"])
                live_rows = table()
                live_answer = gr.Textbox(label="Antwort", interactive=False, lines=4, visible=False)
                live_conditions = gr.Markdown()

        context(
            "Mixture of Experts bedeutet: Ein Router wählt pro Token passende Expertengruppen. Weniger aktive Parameter senken den Rechenaufwand, machen die übrigen Gewichte aber nicht überflüssig. Strata kann Gewichte im Host halten und GPU-Speicher entlasten. Das kann Start und Latenz verändern; die tatsächliche Wirkung hängt von Quantisierung, Engine, Kontext und Platzierung ab.",
            "Erst prüfen, **ob** das Modell mit deinem Kontext startet. Danach messen, **wie schnell** es antwortet. Laufende Parameter, GGUF-Dateigröße und belegter VRAM beantworten unterschiedliche Fragen.",
            "- [Strata 0.2.26](https://github.com/Niko1221/Strata/releases/tag/v0.2.26) · Qwen4-Unterstützung und veröffentlichte 3090-Probe.\n"
            "- [Strata-Modellkarte](https://huggingface.co/strata-engine/Qwen4-35B-A3B-Strata) · Modellpakete, Quantisierung und separate Lookup-Datei.",
        )

        start.click(load_comparison, [prediction], [status, result, rows, observation, details, conditions, state, feedback, decision], **READ_EVENT)
        decision.input(transfer_feedback, [state, decision], feedback, **READ_EVENT)
        live.click(live_comparison, outputs=[live_status, live_rows, live_answer, live_conditions], **LIVE_EVENT)
