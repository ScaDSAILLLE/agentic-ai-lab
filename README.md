# ScaDS.AI Agentic AI Performance Lab

Praxisstationen für den *Agentic AI Tech Deep Dive* am 7. Dezember 2026. Teilnehmende öffnen eine LAN-Adresse und arbeiten im Browser. Die Textinferenz läuft in WSL2 auf der Windows-11-Workstation; der Windows-Pfad bleibt für den Zielbetrieb dokumentiert.

| Station | Experiment | Technik |
|---|---|---|
| [TriAttention](apps/kv-cache/README.md) | Full Attention mit TriAttention (2.048 Einträge) vergleichen und Evictions sichtbar machen. | Qwen3-8B, TriAttention, RTX 3090 unter WSL2 |
| [Strata](apps/moe-strata/README.md) | GPU-only-Probe, Strata-Platzierung und Latenz auf einer RTX 3090. | Qwen4-35B-A3B, Strata 0.2.28, RTX 3090 unter WSL2/Linux (Windows-Pfad dokumentiert) |
| [TTS](apps/tts/README.md) | Sopro und OmniVoice mit derselben Durchsage; Streaming gegen Datei. | Sopro auf CPU, OmniVoice auf CUDA |

## Gradio-Oberfläche (optional)

Die bisherige Oberfläche bleibt unter <http://127.0.0.1:8000/> bestehen. Zusätzlich
gibt es eine portable Gradio-Oberfläche mit den drei Tabs TriAttention, Strata und
Sprachausgabe. Sie startet keine Modelle oder Worker; der Gateway muss laufen.

```bash
# einmalig
cd gradio_app && uv sync && cd ..

# Gateway und vorhandene Backends
./scripts/start-lab-wsl.sh
./scripts/start-triattention-wsl.sh

# Gradio lokal oder als Workshop-Link
./scripts/start-gradio-wsl.sh
cd gradio_app && uv run app.py --share
```

Gradio ist im eigenen Lockfile auf **6.22.0** fixiert. Für den Share-Link kann
`LAB_GRADIO_AUTH=benutzer:passwort` gesetzt werden. Details, Windows-Start und
Grenzen stehen in [docs/gradio-app.md](docs/gradio-app.md) und
[gradio_app/README.md](gradio_app/README.md).

## Lokal ansehen

Im Repo-Hauptordner mit Python 3.11:

```bash
python3 server.py
```

[http://127.0.0.1:8000](http://127.0.0.1:8000) öffnet das Lab. Ohne Live-Backend laden die Textstationen eine klar markierte Testvorschau aus `fixtures/`; echte Messungen liegen unter `runs/`.

Strata auf diesem Rechner:

```bash
./scripts/setup-strata-wsl.sh
./scripts/start-strata-wsl.sh --plan
./scripts/start-strata-wsl.sh
./scripts/start-lab-wsl.sh
./scripts/verify-live.sh
```

GPU-only-Referenz A (llama.cpp, dieselbe Qwen4-GGUF):

```bash
./scripts/download-qwen4-gguf.py
./scripts/start-moe-reference.sh
.venv-omni/bin/python scripts/record-moe-gpu-only.py
./scripts/start-moe-reference.sh --stop
.venv-omni/bin/python scripts/compose-moe-reference.py --a /tmp/moe-gpu-only.json
```

TriAttention lokal aufsetzen:

```bash
./scripts/setup-triattention-wsl.sh
./scripts/start-triattention-wsl.sh
LAB_OMNI_DISABLED=1 ./scripts/start-lab-wsl.sh
```

Der Runner startet vLLM pro Variante auf GPU 0; OmniVoice bleibt für den KV-Block pausiert. Details und der Windows-Zielpfad stehen in [docs/setup-triattention-wsl.md](docs/setup-triattention-wsl.md) und [docs/windows.md](docs/windows.md).

## Konfiguration

| Variable | Bedeutung |
|---|---|
| `LAB_KV_RUNNER_URL` | TriAttention-Runner mit `/health` und `/run` |
| `LAB_KV_EXPECTED` | erwarteter Modell-Token im Health-Status, Standard `qwen3` |
| `LAB_MOE_URL` | Strata-API, lokal zum Beispiel `http://127.0.0.1:8082` |
| `LAB_MOE_MODEL` | Modell-ID für den OpenAI-kompatiblen Aufruf |
| `LAB_MOE_EXPECTED` | Erwartete Modell-Tokens, Standard `strata,qwen4`; schützt vor dem alten llama.cpp-Backend |
| `LAB_MOE_PLACEMENT`, `LAB_MOE_ENGINE`, `LAB_MOE_HARDWARE`, `LAB_MOE_CONTEXT` | Beschriftung der tatsächlichen Strata-Konfiguration im Manifest |
| `LAB_MOE_API_KEY` | optionaler Backend-Schlüssel, bleibt im Gateway |
| `LAB_SOPRO_URL`, `LAB_OMNI_URL` | TTS-Worker |
| `LAB_RUNS_ROOT` | optionaler Pfad für Messpakete, Standard `runs/` |
| `LAB_GATEWAY_URL` | Gateway für die Gradio-App, Standard `http://127.0.0.1:8000` |
| `LAB_GATEWAY_TOKEN` | optionaler Bearer-Token für das Gateway |
| `LAB_GRADIO_AUTH` | optionaler Zugangsschutz für den Gradio-Share-Link, Format `benutzer:passwort` |
| `LAB_GRADIO_QUEUE_SIZE` | wartende Live-Anfragen in Gradio, Standard und Obergrenze `5` |

## Meetup durchführen

- [Strata in WSL einrichten](docs/setup-strata-wsl.md): Terminal, Modell, Engine, Live-Gateway und Stoppen.
- [Windows-Setup und LAN-Probe](docs/windows.md): Zielbetrieb, GPU-Zuordnung, Voice-Referenz, Referenzläufe und Lasttest.
- [Gradio-Oberfläche](docs/gradio-app.md): lokaler Start, Share-Link, Zugangsschutz und Betriebsregeln.
- [Workshop-Konzept](docs/workshop.md): Arbeitsblätter, Ablauf, Moderationshinweise und Abnahmepunkte.
- [Quellen](docs/sources.md): TriAttention, Strata und TTS-Dokumentation.

Modelle, private Sprachreferenz und lokale Messdaten liegen in den in `.gitignore` aufgeführten Pfaden. Die Oberfläche kennzeichnet Live-Messung, Aufzeichnung, Testvorschau und Paper-Wert getrennt. Eine nicht verifizierte Station bleibt im Zustand „Wartet auf GPU-Lauf“.
