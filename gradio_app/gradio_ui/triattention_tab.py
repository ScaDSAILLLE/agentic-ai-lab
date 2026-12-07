"""Guide readers through the KV-cache measurement and the published benchmark."""

import gradio as gr

from gradio_ui.station import LIVE_EVENT, READ_EVENT, context, intro, primary, table, table_update
from modules.comparisons import KV_HEADERS, kv_plot, kv_summary, measured, provenance
from modules.gateway import GatewayError
from modules.presentation import kv_result_set, number
from modules.runs import run_kv
from modules.service import GATEWAY, JOBS, session_key

LONG = "aime25-11"
SHORT = "aime25-01"
PAPER = """
**Was bringt das bei der Inferenz?** Im [Paper (Tabelle 4)](https://arxiv.org/html/2604.04921v1) verglichen die Autoren Qwen3-8B auf dem Mathe-Benchmark AIME25:

| Methode | Korrekte Lösungen | Durchsatz im Paper |
|---|---:|---:|
| Full Attention | 40,8 % | 222,8 Token/s |
| TriAttention · 3.072 KV-Einträge | 40,8 % | 563,5 Token/s |
| TriAttention · 2.048 KV-Einträge | 32,9 % | – |

Mit **3.072 Einträgen** erreichte der Benchmark rund **2,5-mal so viel Durchsatz** bei gleicher Trefferquote. Beim kleineren Budget sank die Trefferquote. Der Benchmark-Durchsatz ist nicht mit der Ausgaberate einer einzelnen Anfrage auf dieser Workstation gleichzusetzen.
"""


def _result(run: dict, task: str):
    rows, observation = kv_summary(run, task)
    figure = kv_plot(run, task)
    note = "Die gepunktete Linie zeigt das Zielbudget einschließlich Prompt. Zwischen Eingriffen kann die Belegung darüber liegen." if figure and figure.layout.shapes else ""
    if rows and figure is None:
        note = "Zu dieser Messung ist keine Cache-Kurve verfügbar. Die Tabelle zeigt die gemeldeten Höchstwerte."
    return (gr.update(value=figure, visible=figure is not None), table_update(KV_HEADERS, rows),
            "\n\n".join(filter(None, (observation, note))))


def _conditions(run: dict, task: str) -> str:
    _, results, _ = kv_result_set(run, task)
    settings = next((item for item in run.get("tasks", []) if item.get("id") == task), {})
    limit = settings.get("max_output_tokens")
    limit_line = f" Beide Varianten durften höchstens {number(limit)} neue Tokens erzeugen." if limit else ""
    task_line = "Die Aufzeichnung verwendet dieselbe AIME25-Matheaufgabe für beide Varianten."
    if not results.get("full") or not results.get("2048"):
        task_line = "Für diesen Versuch liegt nur eine der beiden Varianten vor."
    return task_line + limit_line + """

Ein KV-Eintrag enthält Zwischenergebnisse für die Aufmerksamkeit auf ein Token. Die Kurve nutzt Tokenzahlen und gemeldete Cache-Eingriffe; deren Position auf der Zeitachse der Ausgabe ist geschätzt. Die Messung zeigt weder die gesamte VRAM-Belegung noch einen direkten Vergleich der Antwortqualität über mehrere Aufgaben.
"""


def load_comparison(task: str):
    task = task if task in (LONG, SHORT) else LONG
    try:
        run = GATEWAY.kv_data(task).get("recording")
    except GatewayError:
        run = None
    if not measured(run) or not kv_result_set(run, task)[1]:
        return ("Keine lokale Aufzeichnung für diese Aufgabe. Der veröffentlichte Benchmark steht unten.",
                gr.update(value=None, visible=False), table_update(KV_HEADERS, []), "", gr.update(visible=False), "")
    return (provenance(run), *_result(run, task), gr.update(visible=True), _conditions(run, task))


def live_comparison(request: gr.Request):
    job = JOBS.begin(session_key(request))
    partial = {"kind": "measurement", "origin": "live", "variants": [], "results": {LONG: {}}, "series": {LONG: {}}}
    try:
        yield "Live-Messung wird vorbereitet …", *_result(partial, LONG)
        data = GATEWAY.kv_data(LONG)
        if not (data.get("live") or {}).get("available"):
            yield "Der TriAttention-Runner ist gerade nicht verfügbar.", gr.skip(), gr.skip(), gr.skip()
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
                yield provenance(event["run"]), *_result(event["run"], LONG)
                return
        yield "Live-Messung ohne vollständiges Ergebnis beendet.", gr.skip(), gr.skip(), gr.skip()
    except GatewayError:
        yield "Live-Messung nicht verfügbar oder unterbrochen.", gr.skip(), gr.skip(), gr.skip()
    finally:
        JOBS.end(job)


def build_triattention_tab() -> None:
    with gr.Tab("TriAttention", id="triattention"):
        with gr.Column(elem_classes=["lab-section"]):
            intro("Langer Kontext braucht Speicher: Wie hilft TriAttention?",
                  "Je länger der Kontext, desto mehr Grafikspeicher braucht der KV-Cache. Darin speichert das Modell Zwischenergebnisse, damit es frühere Tokens bei der nächsten Ausgabe nicht erneut berechnen muss. TriAttention begrenzt diesen Speicherbedarf. Die entscheidende Frage: Bleiben die Informationen erhalten, die das Modell für eine korrekte Antwort braucht?")
            gr.Markdown("### Qwen3-8B: ohne und mit Cache-Budget")
            gr.Markdown("Öffne zuerst die lange Messung und verfolge, wie sich die beiden Kurven voneinander lösen. Die kurze Kontrolle zeigt, was passiert, wenn der Cache klein bleibt.")
            task = gr.Dropdown([("Lange Generierung", LONG), ("Kurze Kontrolle", SHORT)], value=LONG, label="Aufzeichnung", interactive=True)
            with gr.Row():
                start = primary("Messung anzeigen")
            status = gr.Markdown(elem_classes=["lab-note"])
            plot = gr.Plot(visible=False, show_label=False, buttons=[], elem_id="kv-plot")
            rows = table()
            observation = gr.Markdown()
            with gr.Accordion("So wurde gemessen", open=False, visible=False) as details:
                conditions = gr.Markdown()
            with gr.Accordion("Optional: langen Lauf live wiederholen", open=False):
                live = gr.Button("TriAttention live starten", size="sm")
                live_status = gr.Markdown("Ein Live-Lauf kann mehrere Minuten dauern.", elem_classes=["lab-note"])
                live_plot = gr.Plot(visible=False, show_label=False, buttons=[])
                live_rows = table()
                live_note = gr.Markdown()

        context(
            "**Warum Trigonometrie?** Das Modell nutzt Drehungen, um die Position eines Tokens zu berücksichtigen. Mao et al. zeigen: Vor diesen Drehungen liegen die Vektoren, mit denen das Modell frühere Tokens sucht und bewertet, oft dicht um typische Mittelpunkte. Aus diesen Mittelpunkten lässt sich mit Sinus und Kosinus abschätzen, welche Abstände das Modell bevorzugt. TriAttention nutzt diese Schätzung, um bei knappem Cache die voraussichtlich weniger wichtigen Einträge zu entfernen.\n\n"
            "**Was bringt das praktisch?** Ein kleinerer Cache lässt auf derselben GPU mehr Platz für lange Kontexte oder parallele Anfragen. In der Demo der Autoren scheiterte OpenClaw mit einem 32B-Modell auf einer 24-GB-GPU ohne Kompression am Speicherlimit. Mit TriAttention schloss der Agent die Aufgabe ab. Der Mathe-Benchmark zeigt zugleich, warum die Budgetwahl zählt: Bei 3.072 Einträgen blieb die Trefferquote gleich; bei 2.048 sank sie.\n\n" + PAPER,
            "Cache-Budget und Antwortqualität getrennt prüfen: Messen, wo die Belegung sinkt, und mit vollständigen Referenzantworten kontrollieren, was erhalten bleibt.",
            "- [TriAttention-Paper](https://arxiv.org/abs/2604.04921) · Verfahren und Benchmarks.\n"
            "- [Projektseite](https://weianmao.github.io/tri-attention-project-page/) · Visualisierte Ergebnisse.\n"
            "- [Code](https://github.com/WeianMao/triattention) · Implementierung und Reproduktion.",
        )
        gr.on([start.click, task.input], load_comparison, [task], [status, plot, rows, observation, details, conditions],
              trigger_mode="always_last", **READ_EVENT)
        live.click(live_comparison, outputs=[live_status, live_plot, live_rows, live_note], **LIVE_EVENT)
