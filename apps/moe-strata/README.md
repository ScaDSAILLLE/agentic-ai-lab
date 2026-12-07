# Strata · Qwen4-35B-A3B auf einer RTX 3090

Die Station zeigt die tatsächliche Platzierung von Qwen4-35B-A3B auf einer RTX 3090. Die GPU-only-Probe und die A/B-Läufe kommen aus Aufzeichnungen. Der Live-Lauf nutzt eine vorbereitete Strata-Konfiguration.

## Live-Schnittstelle

`backends.StrataBackend` spricht die lokale OpenAI-kompatible API an:

- `GET /health` mit Ladezustand
- `GET /v1/models` mit Modell-ID
- `POST /v1/chat/completions` mit Streaming und `stream_options.include_usage`
- `GET /metrics` als JSON, falls die Engine Telemetrie liefert

`LAB_MOE_EXPECTED` verhindert, dass ein llama.cpp-Server mit Qwen3 als Strata-Backend durchgeht. Live wird erst angezeigt, wenn Health, Modell-ID und Endpunkt zusammenpassen.

## Vergleich

Eine Zeile pro tatsächlich getesteter Kombination aus Backend, Modell und Platzierung. A ist GPU-only in der Referenz-Engine, B ist Strata mit demselben GGUF, C ist optionaler Host-Offload oder Ultra. Bei OOM, inkompatiblem Loader oder fehlendem Vergleichslauf bleiben Durchsatz und Faktor leer. Ein OOM ist ein gültiges Workshop-Ergebnis.

## Live auf diesem Rechner

Strata läuft hier über das offizielle Linux-Terminal in WSL2:

```bash
./scripts/setup-strata-wsl.sh
./scripts/start-strata-wsl.sh --plan
./scripts/start-strata-wsl.sh
./scripts/start-lab-wsl.sh
./scripts/verify-live.sh
```

Die aktuelle Live-Konfiguration ist Qwen4-35B-A3B UD-Q4_K_XL, GPU 1, 8192 Kontext, ein Slot, Vision/MTP/Loop aus. Die Modell-ID ist `qwen4-35b-a3b-ud-q4_k_xl`.

## Aufzeichnung

`runs/moe/<run_id>/` enthält Manifest, Ergebnisse und Logauszug. Die Vorschau unter `fixtures/moe/` zeigt die Bedienung, ist aber nicht referenzfähig. Die separate PLE-Tabelle wird getrennt von den MoE-Gewichten bilanziert; Dateigröße ist keine GPU-Belegung.

## GPU-only-Referenz A

Der Referenzlauf nutzt llama.cpp b13032 mit derselben Unsloth-GGUF wie Strata, auf GPU 0:

```bash
./scripts/start-moe-reference.sh
.venv-omni/bin/python scripts/record-moe-gpu-only.py --out /tmp/moe-gpu-only.json
./scripts/start-moe-reference.sh --stop
```

Der gemessene A-Lauf belegt fast die ganze 3090; die PLE-Tabelle liegt im Host-RAM. B wird mit derselben GGUF über Strata auf GPU 1 gemessen. A und B werden mit `scripts/compose-moe-reference.py` zu einem echten A/B-Messpaket unter `runs/moe/` zusammengeführt. C kann als optionale Balanced-Demo mit eigener Quantisierung ergänzt werden.

## Betrieb

Die vollständige Anleitung steht in [docs/setup-strata-wsl.md](../../docs/setup-strata-wsl.md): Strata 0.2.28, Qwen4 UD-Q4_K_XL, eine 3090, Port 8082, ein Slot, 8192 Kontext. Vision, Loop, MTP und Thinking im Vergleich deaktiviert halten.
