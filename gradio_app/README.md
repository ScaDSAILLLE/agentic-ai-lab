# Agentic AI Performance Lab · Gradio

Drei Zehn-Minuten-Stationen: Cache-Druck bei langem Kontext, Modellplatzierung auf einer RTX 3090 und Sprachsynthese auf CPU und GPU.

## Start

Aus `gradio_app/` mit den bestehenden Backends und dem Gateway auf der Workshop-Workstation:

```bash
uv sync --locked
uv run app.py
uv run app.py --share  # alternativ: temporärer Workshop-Link
```

Lokal: <http://127.0.0.1:7860>. Die getrennte Umgebung nutzt **Gradio 6.22.0**. Die App startet keine Backends. `LAB_GATEWAY_URL` (Standard `http://127.0.0.1:8000`), optionalen Bearer-Token und `LAB_GRADIO_AUTH` für den Share-Zugang in `.env.example` nachschlagen. Für Windows/WSL und die Host-Abnahme siehe [Betriebsanleitung](../docs/gradio-app.md).

## Messungen und Fallbacks

| Station | Anbindung | Wenn Daten fehlen |
|---|---|---|
| TriAttention | `GET /api/kv/data?task_id=…`, optional `POST /api/kv` · `aime25-11` und `aime25-01` | Der veröffentlichte Benchmark bleibt sichtbar. Ein lokaler Lauf am Ausgabelimit liefert keinen Qualitätsvergleich. |
| Strata | `GET /api/moe/data?workshop=1` bevorzugt die lokale A/B-Aufzeichnung; `POST /api/moe/chat` streamt Text vom geladenen Qwen4 | Veröffentlichte Referenzwerte stehen getrennt von der Workstation-Messung. OOM setzt einen entsprechend aufgezeichneten Fehler voraus. |
| Sprachausgabe | `GET /api/status`, `POST /api/tts/{sopro,omnivoice}` · gemeinsames editierbares Textfeld, bis zu 500 Zeichen | Beide Aktionen sind unabhängig. Ein vorbereitetes Hörbeispiel bleibt während Live-Läufen verfügbar. |

Für eine freigegebene Sprachaufzeichnung den laufenden Gateway mit beiden Sopro-Modi messen. OmniVoice wird aufgenommen, wenn verfügbar:

```bash
uv run app.py --record-speech runtime_data/speech-workshop
```

Danach Audios und Messwerte anhören/prüfen und `LAB_GRADIO_SPEECH_RECORDING=runtime_data/speech-workshop` in `.env` setzen. Der Ordner muss beim Aufzeichnen neu sein. Die App zeigt für diese freigegebene Aufnahme einen eigenen Button. Browser-Empfang und Wiedergabestart werden nicht gemessen; alle Player geben fertige WAVs aus.

## Tests

```bash
uv sync --locked --extra dev
uv run --locked pytest
```

Gateway-Regression aus dem Repo-Hauptordner: `python3 -m unittest discover -s tests`. Mocks prüfen Datenfluss und Anzeige, die Messwerte für den Workshop werden auf der Hardware bestätigt.
