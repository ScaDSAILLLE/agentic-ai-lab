"""Compare a growing KV cache with a budgeted cache."""

from __future__ import annotations

import re

import gradio as gr

from gradio_ui.station import LIVE_EVENT, READ_EVENT, context, intro, primary, table, table_update
from modules.comparisons import KV_HEADERS, kv_plot, kv_summary, measured, provenance
from modules.gateway import GatewayError
from modules.presentation import kv_result_set, status_label, task_for
from modules.runs import run_kv
from modules.service import GATEWAY, JOBS, session_key

LONG = "aime25-11"
SHORT = "aime25-01"
PAPER = """
#### Paper-Übung · Welche Einstellung würdest du lokal testen?

| Einstellung (AIME25) | Trefferquote | Durchsatz |
|---|---:|---|
| Full Attention | 40,8 % | Referenz |
| TriAttention · 3.072 KV-Tokens | 40,8 % | 2,5× gegenüber Full Attention |
| TriAttention · 2.048 KV-Tokens | 32,9 % | – |

Wähle einen Startpunkt für einen eigenen Test, bei dem die Antwortqualität wichtig bleibt.
Die Zahlen stammen aus dem Paper von Mao et al.; sie sind keine Messung dieser Workstation.
"""
LOCAL_CHOICES = [("Lange Fälle mit bekannten Endantworten testen", "quality"),
                 ("Das kleinere Budget nur nach Peak-Belegung auswählen", "peak")]
PAPER_CHOICES = [("2.048 · das kleinste veröffentlichte Budget zuerst", "2048"),
                 ("3.072 · den Punkt mit gleicher Paper-Trefferquote zuerst", "3072")]


def _result(run: dict, task: str):
    rows, observation = kv_summary(run, task)
    figure = kv_plot(run, task)
    return (
        gr.update(value=figure, visible=figure is not None),
        table_update(KV_HEADERS, rows),
        observation + (" Es wurde keine Cache-Zeitreihe geliefert." if rows and figure is None else "")
        + (" Gepunktete Linie: Cache-Budget einschließlich Prompt." if figure and figure.layout.shapes else ""),
    )


def _details(run: dict, task_id: str) -> str:
    task = task_for(run, task_id) or {}
    _, results, _ = kv_result_set(run, task_id)
    lines = [f"**Referenz:** {task.get('reference_answer', '–')}"]
    for variant, name in (("full", "Full Attention"), ("2048", "TriAttention")):
        result = results.get(variant) or {}
        if not result:
            continue
        match = re.search(r"Antwort\s*:\s*\$?(-?\d+)", result.get("answer") or "", flags=re.I)
        lines.append(f"- **{name}:** {match[1] if match else 'keine auswertbare Endantwort'} · {status_label(result.get('status'))}")
    lines.append("Messaufgabe: AIME25. Das gemeinsame Antwortformat ist `Antwort: <Zahl>`.")
    lines.append("Das Budget zählt KV-Einträge einschließlich des Prompts. Die Kurven basieren auf Tokenzählung bzw. gemeldeten Kompressionsereignissen; sie sind keine VRAM-Messung.")
    return "\n\n".join(lines)


def load_comparison(task: str, prediction: str):
    task = task if task in (LONG, SHORT) else LONG
    try:
        run = GATEWAY.kv_data(task).get("recording")
    except GatewayError:
        run = None
    if not measured(run) or not kv_result_set(run, task)[1]:
        return ("Keine lokale Messung für diese Aufgabe · Paper-Übung",
                gr.update(visible=True), gr.update(visible=True), gr.update(value=PAPER, visible=True),
                gr.update(value=None, visible=False), table_update(KV_HEADERS, []), "",
                gr.update(visible=False), "", {"mode": "paper"}, "",
                gr.update(choices=PAPER_CHOICES, value=None, label="Welches Budget würdest du zuerst lokal testen?"))
    plot, rows, observation = _result(run, task)
    expectation = {"long": "nur beim langen Lauf", "both": "bei beiden Läufen", "none": "bei keinem Lauf"}
    if prediction in expectation:
        observation = f"Du hast Evictions {expectation[prediction]} erwartet. {observation}"
    return (provenance(run), gr.update(visible=True), gr.update(visible=True), gr.update(visible=False),
            plot, rows, observation, gr.update(visible=True), _details(run, task),
            {"mode": "local", "run": run, "task": task}, "",
            gr.update(choices=LOCAL_CHOICES, value=None, label="Du willst längere Lernchats unterstützen. Welcher nächste Test hilft bei der Budgetwahl?"))


def transfer_feedback(state: dict, choice: str) -> str:
    if not choice or not state:
        return ""
    if state["mode"] == "paper":
        start = "3.072 ist ein guter erster Kandidat." if choice == "3072" else "2.048 spart mehr Einträge, ist für dieses Qualitätsziel aber der riskantere Start."
        return f"{start} Im Paper erreichen 3.072 dieselben 40,8 % wie Full Attention; 2.048 liegt bei 32,9 %. Prüfe den Kandidaten mit gleich langen Fällen aus deinem Einsatz."
    _, observed = kv_summary(state["run"], state["task"])
    check = "Teste lange Fälle mit bekannten Antworten und ausreichend Ausgabelimit." if choice == "quality" else "Cache-Größe allein reicht nicht. Teste lange Fälle mit bekannten Antworten und ausreichend Ausgabelimit."
    return f"{check} {observed}"


def live_comparison(request: gr.Request):
    job = JOBS.begin(session_key(request))
    partial = {"kind": "measurement", "origin": "live", "variants": [], "results": {LONG: {}}, "series": {LONG: {}}}
    try:
        yield "Live-Messung wird vorbereitet …", *_result(partial, LONG)
        data = GATEWAY.kv_data(LONG)
        if not (data.get("live") or {}).get("available"):
            yield "Der TriAttention-Runner ist gerade nicht verfügbar.", gr.skip(), gr.skip(), ""
            return
        partial["variants"] = data.get("variants", [])
        for event in run_kv(LONG, job):
            kind = event.get("kind")
            if kind in ("queue", "started", "variant_start"):
                yield "Wartet auf den Gateway …" if kind == "queue" else "Live-Messung läuft …", gr.skip(), gr.skip(), gr.skip()
            elif kind == "variant_result":
                result = event.get("result") or {}
                variant = event.get("variant_id") or result.get("variant_id")
                if variant:
                    partial["results"][LONG][variant] = result
                    partial["series"][LONG][variant] = result.get("series") or {}
                yield "Zwischenergebnis · weitere Daten folgen …", *_result(partial, LONG)
            elif kind == "run" and measured(event.get("run")):
                run = event["run"]
                yield provenance(run), *_result(run, LONG)
                return
        yield "Live-Messung ohne vollständiges Ergebnis beendet.", gr.skip(), gr.skip(), gr.skip()
    except GatewayError:
        yield "Live-Messung nicht verfügbar oder unterbrochen. Der Vergleich oben bleibt bedienbar.", gr.skip(), gr.skip(), gr.skip()
    finally:
        JOBS.end(job)


def build_triattention_tab() -> None:
    with gr.Tab("TriAttention", id="triattention"):
        state = gr.State({})
        with gr.Column(elem_classes=["lab-section"]):
            intro("Was passiert mit dem Cache, wenn der Lernchat lange nachdenkt?",
                  "Du lässt dir einen längeren Lösungsweg erklären. Je mehr Tokens das Modell verarbeitet, desto mehr frühere Zustände kann es für die Aufmerksamkeit zwischenspeichern. Wir vergleichen Qwen3-8B ohne Cache-Budget mit TriAttention bei 2.048 KV-Einträgen.")
            prediction = gr.Radio([("Nur beim langen Lauf", "long"), ("Bei beiden Läufen", "both"),
                                   ("Bei keinem Lauf", "none")], label="Wann muss TriAttention erstmals Einträge entfernen?", value=None)
            with gr.Row():
                start = primary("Läufe vergleichen")
            status = gr.Markdown("Achte auf den ersten Knick und darauf, ob die Endantwort stimmt.", elem_classes=["lab-note"])

        with gr.Column(visible=False, elem_classes=["lab-section"], elem_id="kv-results") as result:
            gr.Markdown("### Cache-Belegung und Endantwort")
            task = gr.Radio([("Langer Lösungsweg", LONG), ("Kurze Kontrolle", SHORT)], value=LONG, visible=False, label="Messaufgabe")
            paper = gr.Markdown(visible=False)
            plot = gr.Plot(visible=False, show_label=False, buttons=[], elem_id="kv-plot")
            rows = table()
            observation = gr.Markdown()
            with gr.Accordion("Endantworten und Messbedingungen", open=False, visible=False) as details:
                answers = gr.Markdown()
            decision = gr.Radio(LOCAL_CHOICES, value=None)
            feedback = gr.Markdown()
            with gr.Accordion("Optional: langen Lauf live wiederholen", open=False):
                live = gr.Button("TriAttention live starten", size="sm")
                live_status = gr.Markdown("Ein Live-Lauf kann mehrere Minuten dauern und auf einen freien Slot warten.", elem_classes=["lab-note"])
                live_plot = gr.Plot(visible=False, show_label=False, buttons=[])
                live_rows = table()
                live_note = gr.Markdown()

        context(
            "Full Attention behält für frühere Tokens Keys und Values. TriAttention nutzt kalibrierte Query-Statistiken und relative Positionen, um weniger nützliche Einträge zu entfernen. Mao et al. berichten für 3.072 KV-Tokens 40,8 % auf AIME25 und 2,5-fachen Durchsatz bei gleicher Trefferquote wie Full Attention. Eine lokale Einzelaufgabe prüft weder dieselbe Trefferquote noch den allgemeinen Wissenserhalt.",
            "Cache-Budget und Antwortqualität getrennt prüfen: Messen, wo die Belegung sinkt, und mit vollständigen Referenzantworten kontrollieren, was erhalten bleibt.",
            "- [Paper von Mao et al.](https://arxiv.org/abs/2604.04921) · Methode, Budgetwahl und AIME25-Ergebnisse.\n"
            "- [Projektseite](https://weianmao.github.io/tri-attention-project-page/) · Visualisierung der Methode.\n"
            "- [TriAttention-Repository](https://github.com/WeianMao/triattention) · Implementierung und Reproduktion.",
        )

        gr.on([start.click, task.input], load_comparison, [task, prediction],
              [status, result, task, paper, plot, rows, observation, details, answers, state, feedback, decision],
              trigger_mode="always_last", **READ_EVENT)
        decision.input(transfer_feedback, [state, decision], feedback, **READ_EVENT)
        live.click(live_comparison, outputs=[live_status, live_plot, live_rows, live_note], **LIVE_EVENT)
