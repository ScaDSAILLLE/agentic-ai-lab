"""Local and published placement comparisons, followed by a live Qwen4 chat."""

import json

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
from modules.runs import run_chat
from modules.service import GATEWAY, JOBS, session_key

BENCH_ROOT = "https://github.com/Niko1221/Strata/blob/main/docs/bench-results"
BENCHMARKS = f"""
**Einordnung mit veröffentlichten Messungen**

| System | Qwen4-35B-A3B | Ausgabetempo |
|---|---|---:|
| RTX 3090 · Strata 0.1.73 | UD-Q4_K_M, kurzer Chat | 143,7 Token/s (Median) |
| 3 × Tesla à 32 GiB · llama.cpp b12973 | UD-Q8_K_XL | 51 Token/s |
| Dieselben 3 Tesla · Strata 0.1.73 | UD-Q8_K_XL, mit MTP | 105,3 Token/s (Median) |

Der [3090-Bericht]({BENCH_ROOT}/2026-12-04-community-rtx-3090-qwen4-35b-a3b/README.md) zeigt, welches Tempo mit einer einzelnen Karte möglich war. Im [Tesla-Bericht]({BENCH_ROOT}/2026-12-04-community-3x-tesla-32gb-qwen4-35b-a3b/README.md) war die Strata-Konfiguration auf demselben Rechner schneller als llama.cpp; sie nutzte auch MTP, das Ausgabetokens vorhersagt. Die Werte stammen aus unterschiedlichen Setups. Einen Geschwindigkeitsvorteil für dieselbe Quantisierung auf **unserer 3090** belegt nur der lokale Vergleich.
"""


def load_comparison():
    try:
        data = GATEWAY.moe_data()
    except GatewayError:
        data = {}
    run = data.get("reference") or data.get("recording")
    _, rows = strata_pair(run)
    if not rows:
        return ("Keine lokale Aufzeichnung verfügbar. Die veröffentlichten Vergleichswerte stehen unten.",
                table_update(STRATA_HEADERS, []), "", gr.update(visible=False), "")
    source = run.get("source") or {}
    conditions = " · ".join(f"{label}: {short(source[key])}" for key, label in (
        ("hardware", "Hardware"), ("engine", "Engine"), ("quantization", "GGUF"), ("context", "Kontextlimit"),
    ) if source.get(key))
    placement = [short(row.get("placement"), 220) for row in rows if row.get("placement")]
    details = "\n\n".join(filter(None, [conditions, *placement,
        "GPU- und Host-Werte können unterschiedliche Größen erfassen, etwa Kartenbelegung und Experten-Cache. — bedeutet: nicht gemeldet."]))
    return (provenance(run), table_update(STRATA_HEADERS, strata_table(rows)),
            strata_observation(run, rows), gr.update(visible=True), details)


def chat_payload(message, history):
    if not isinstance(message, str) or not 1 <= len(message.strip()) <= 800:
        raise ValueError("Bitte 1 bis 800 Zeichen als Text eingeben.")
    messages = [{"role": "user", "content": message.strip()}]
    # Keep only recent complete text turns and respect the gateway's JSON body limit.
    for i in range(len(history) - 2, max(-1, len(history) - 7), -2):
        pair = history[i:i + 2]
        if [item.get("role") for item in pair] != ["user", "assistant"] or not all(
            isinstance(item.get("content"), str) and item["content"].strip() for item in pair
        ):
            break
        candidate = [{"role": item["role"], "content": item["content"]} for item in pair] + messages
        if len(json.dumps({"messages": candidate}).encode()) > 4096:
            break
        messages = candidate
    if len(json.dumps({"messages": messages}).encode()) > 4096:
        raise ValueError("Die Nachricht ist zu lang. Bitte kürzer formulieren.")
    return messages


def chat_reply(message: str, history: list, request: gr.Request):
    try:
        messages = chat_payload(message, history)
    except ValueError as exc:
        yield "", str(exc)
        return
    job = JOBS.begin(session_key(request))
    answer = ""
    try:
        yield "", "Strata verarbeitet die Anfrage …"
        for event in run_chat(messages, job):
            if event.get("kind") == "text" and isinstance(event.get("delta"), str):
                answer += event["delta"]
                yield answer, "Antwort läuft …"
            elif event.get("kind") == "queue":
                yield answer, "Wartet auf den Strata-Slot …"
            elif event.get("kind") == "result":
                status = "Antwort fertig."
                if event.get("status") == "truncated":
                    status = "Chat-Ausgabelimit erreicht. Für mehr Details stelle eine kurze Anschlussfrage."
                yield event.get("answer") or answer, status
                return
        yield answer, "Strata hat keine vollständige Antwort geliefert."
    except GatewayError as error:
        if error.status == 404:
            yield answer, "Dem Lab-Gateway fehlt die Chat-Route. Bitte die Workshop-Leitung, den Gateway nach dem Update neu zu starten."
            return
        hints = {
            "gateway_unreachable": "Der Lab-Gateway ist gerade nicht erreichbar.",
            "strata_unreachable": "Der Gateway erreicht die Strata-API nicht. Bitte die Workshop-Leitung, den Strata-Start zu prüfen.",
            "strata_loading": "Strata lädt noch. Versuche es in einem Moment erneut.",
            "strata_model": "Strata meldet kein passendes Qwen4-Modell. Bitte die Workshop-Leitung, das geladene Modell zu prüfen.",
            "strata_auth": "Der Zugriff auf Strata wurde abgelehnt. Bitte die Workshop-Leitung, den API-Schlüssel zu prüfen.",
            "strata_rejected": "Strata hat die Chat-Anfrage abgelehnt. Die Workshop-Leitung kann die API direkt prüfen.",
            "strata_empty": "Strata hat keinen Antworttext geliefert.",
            "strata_reasoning_only": "Qwen4 hat vor dem Ausgabelimit keinen Antworttext geliefert. Bitte die Workshop-Leitung, Thinking für den Workshop zu deaktivieren.",
        }
        yield answer, hints.get(error.code, "Die Strata-Antwort wurde unterbrochen. Versuche es erneut.")
    finally:
        JOBS.end(job)


class WorkshopChat(gr.ChatInterface):
    """Use Gradio's chat layout, with admission and generation in one queued event."""

    def _setup_events(self):
        # Gradio 6.22's default chain clears/locks the input before attempting to
        # join the queue. A full queue then leaves the field locked. This event
        # changes the field only after Gradio has accepted the request.
        self.textbox.submit(
            self._workshop_submit, [self.textbox, self.chatbot_state],
            [self.chatbot, self.chatbot_state, self.textbox, *self.additional_outputs],
            api_name="workshop_qwen4", **LIVE_EVENT,
        )

    def _workshop_submit(self, message: str, history: list, request: gr.Request):
        try:
            chat_payload(message, history)
        except ValueError as exc:
            yield gr.skip(), gr.skip(), gr.skip(), str(exc)
            return
        visible = [*history, {"role": "user", "content": message.strip()}]
        yield visible, gr.skip(), gr.update(value="", interactive=False), "Strata verarbeitet die Anfrage …"
        answer = ""
        status = ""
        for answer, status in self.fn(message, history, request):
            displayed = [*visible, {"role": "assistant", "content": answer}] if answer else visible
            yield displayed, gr.skip(), gr.skip(), status
        if answer:
            yield gr.skip(), displayed, gr.update(interactive=True), status
        else:
            yield history, gr.skip(), gr.update(value=message, interactive=True), status


def build_strata_tab() -> None:
    with gr.Tab("Strata", id="strata"):
        with gr.Column(elem_classes=["lab-section"]):
            intro("Passt Qwen4-35B-A3B auf eine einzelne RTX 3090? Und wenn ja, wie?",
                  "Qwen4-35B-A3B hat rund 35 Milliarden Parameter, verwendet aber pro Token nur etwa 3 Milliarden. Das spart Rechenarbeit. Die übrigen Experten müssen trotzdem verfügbar bleiben, weil das Modell pro Token andere auswählt. Strata hält häufig benötigte Gewichte im Grafikspeicher und lagert andere aus. So kann eine Karte mit 24 GiB ein Modell ausführen, das nicht vollständig in ihren VRAM passen muss.")
            gr.Markdown("### llama.cpp und Strata im Vergleich")
            gr.Markdown("Lies zuerst den Startstatus. Wenn beide Varianten antworten, zeigt **Token/s**, wie schnell neuer Text entsteht. Die Zeit bis zum ersten Token sagt, wann die Antwort beginnt.")
            with gr.Row():
                start = primary("Lokale Messung anzeigen")
            status = gr.Markdown(elem_classes=["lab-note"])
            rows = table()
            observation = gr.Markdown()
            with gr.Accordion("Lokale Messbedingungen", open=False, visible=False) as details:
                conditions = gr.Markdown()
            with gr.Accordion("Externe Benchmarks: RTX 3090 und llama.cpp-Vergleich", open=True):
                gr.Markdown(BENCHMARKS, elem_classes=["lab-table"])

        with gr.Column(elem_classes=["lab-section"]):
            gr.Markdown("### Qwen4 live ausprobieren\n\nDer Chat nutzt das bereits geladene Strata-Modell. Der Verlauf bleibt in deiner Sitzung. Bitte keine vertraulichen Daten eingeben.")
            chat_status = gr.Markdown("Der Chat teilt sich die Live-Warteschlange mit den anderen Messungen.", elem_classes=["lab-note"])
            WorkshopChat(
                chat_reply, chatbot=gr.Chatbot(height=265, layout="bubble", buttons=[],
                                               allow_tags=False, placeholder="Schreib eine Nachricht, um Qwen4 auszuprobieren."),
                textbox=gr.Textbox(placeholder="Nachricht an Qwen4", max_length=800, label="Nachricht an Qwen4",
                                   submit_btn="Senden", stop_btn=False),
                additional_outputs=[chat_status], autofocus=False,
                analytics_enabled=False, fill_height=False, save_history=False,
            )

        context(
            "Der Router eines **Mixture-of-Experts-Modells** wählt für jedes Token passende Spezialisten. Strata hält häufig genutzte Experten auf der GPU und kann andere aus dem Hauptspeicher nachladen. So müssen nicht alle Gewichte gleichzeitig im VRAM liegen. Das Nachladen kostet Zeit: Neben freiem VRAM zählen daher **genug RAM und die Geschwindigkeit der Verbindung zur GPU**. Bei Qwen4 braucht auch eine separate Nachschlagetabelle Platz; je nach Aufbau wird sie aus RAM oder von der SSD gelesen. Plane **SSD-Platz für Modell und Zusatzdateien** ein. Muss der Rechner während der Ausgabe häufig von der SSD lesen, kann das Tempo sinken.\n\n"
            "**Quantisierung** speichert Gewichte mit weniger Bits. Das senkt den Speicherbedarf, kann aber die Antworten verändern. Gewichte auszulagern ist ein anderer Hebel: So kannst du je nach Rechner eine weniger stark quantisierte Variante nutzen.",
            "Optimierte Inferenz-Engines können größere Modelle auf begrenzter GPU-Hardware nutzbar machen, ohne für den VRAM allein besonders stark quantisieren zu müssen. Plane RAM und SSD mit ein und prüfe Tempo und Antwortqualität auf deinen eigenen Aufgaben.",
            "- [Wie Strata funktioniert](https://github.com/Niko1221/Strata/blob/main/docs/HOW_IT_WORKS.md) · Platzierung und Ablauf der Inferenz.\n"
            "- [Qwen4-Modellkarte für Strata](https://huggingface.co/strata-engine/Qwen4-35B-A3B-Strata) · Modellpakete, Zusatzdateien und Quantisierungsvergleich.",
        )
        start.click(load_comparison, outputs=[status, rows, observation, details, conditions], **READ_EVENT)
