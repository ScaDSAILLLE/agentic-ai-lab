# Strata in WSL einrichten

Dieser Pfad läuft auf dem vorhandenen WSL2-Host und nutzt die offizielle Linux-Terminal-Version von Strata. Er ist die lokale Umsetzung für diesen Rechner; der Windows-Pfad bleibt in [windows.md](windows.md) dokumentiert.

## Voraussetzungen

- WSL2 mit NVIDIA-Treiber, `nvidia-smi` sieht die RTX 3090.
- Alte llama-Dienste auf Port 8081/8082 sind gestoppt.
- Freier Platz für Engine, Modell, PLE und Vorbereitung: zusammen ca. 55–65 GB.
- Genug WSL-RAM. Auf diesem Host sind es 62 GB; das reicht für UD-Q4_K_XL bei 8K Kontext, ist aber knapp. Bei OOM WSL-Speicher über `.wslconfig` erhöhen und WSL neu starten.

## Installation

```bash
./scripts/setup-strata-wsl.sh
```

Das Skript lädt den Installer 0.2.28, prüft die SHA-256 aus `SHA256SUMS.txt` und installiert das Terminal im Benutzerprofil. Kein Root nötig. Danach:

```bash
export PATH="$HOME/.local/bin:$PATH"
strata --version
strata launch --status
```

## Plan prüfen

```bash
./scripts/start-strata-wsl.sh --plan
```

Konfiguration: **Qwen4-35B-A3B UD-Q4_K_XL**, GPU 1, 8192 Kontext, 1 Slot, Vision/MTP/Loop aus, Thinking aus, Port 8082, Zugriff lokal. Das ist dieselbe GGUF wie im GPU-only-Referenzlauf.

## Starten

```bash
./scripts/start-strata-wsl.sh
```

Beim ersten Start werden Engine und Modell nach `~/models/strata` geladen. Danach:

```bash
strata launch --status
curl -fsS http://127.0.0.1:8082/health
curl -fsS http://127.0.0.1:8082/v1/models
curl -fsS http://127.0.0.1:8082/metrics
```

Die Modell-ID ist `qwen4-35b-a3b-ud-q4_k_xl`. Das Gateway nutzt `LAB_MOE_EXPECTED=qwen4`.

## Gateway

```bash
export LAB_MOE_URL=http://127.0.0.1:8082
export LAB_MOE_EXPECTED=qwen4
export LAB_MOE_PLACEMENT='Strata UD-Q4_K_XL · RTX 3090 · 8192 Kontext'
export LAB_MOE_ENGINE='strata-q4-lite 0.1.75.1 · GGUF'
export LAB_MOE_HARDWARE='RTX 3090 24 GB · WSL2 · CUDA 13'
export LAB_MOE_CONTEXT=8192
python3 server.py --host 0.0.0.0 --port 8000
```

Danach `./scripts/verify-live.sh` ausführen und einen Lauf über `POST /api/moe` mit `{"task_id":"assistant-brief"}` starten.

## Stoppen

```bash
./scripts/start-strata-wsl.sh --stop
```

Der Modellordner bleibt erhalten. Ein erneuter Start lädt die Gewichte nicht erneut herunter, muss sie aber wieder in den Speicher laden.

## Bekannte Grenzen

- `nvidia-smi` zeigt in diesem WSL-Setup beide GPUs mit demselben belegten Speicher; die Engine-Telemetrie aus `/metrics` ist für die Platzierung maßgeblich.
- Die Strata-Dokumentation nennt Qwen4 nicht überall in der öffentlichen Modellliste. Release 0.2.28 und der Code enthalten `qwen4-35b-a3b`; nach dem Start immer `/v1/models` prüfen.
- Ein GPU-only-Referenzlauf ist mit der Strata-Engine nicht automatisch derselbe Vergleich wie eine separate Referenz-Engine. Ein fehlender oder inkompatibler Lauf wird als solcher gespeichert, nicht als Durchsatz erfunden.


## GPU-only-Referenz A

Der Referenzlauf nutzt dieselbe Unsloth-GGUF wie Strata, aber llama.cpp b13032 auf GPU 0:

```bash
./scripts/download-qwen4-gguf.py   # nur einmal, ca. 36 GB
./scripts/start-moe-reference.sh
.venv-omni/bin/python scripts/record-moe-gpu-only.py --out /tmp/moe-gpu-only.json
./scripts/start-moe-reference.sh --stop
```

Die Messung ist ein echter GPU-Lauf: Der Server belegt fast die ganze 3090; die PLE-Tabelle kann im Host-RAM liegen. Danach B mit Strata messen und A/B zusammenführen:

```bash
.venv-omni/bin/python scripts/compose-moe-reference.py \
  --a /tmp/moe-gpu-only.json --b-run <B-run-id> --c-run <C-run-id>
```

A und B verwenden dieselbe GGUF, denselben Prompt, 8192 Kontext und einen Slot. C ist die optionale Balanced-Demo mit anderer Quantisierung.

### Wenn die GPU-only-Probe tatsächlich mit OOM scheitert

Den Referenzversuch mit freier Karte ausführen. Die Logzeile muss einen
GPU-Speicherfehler bestätigen. Für die passende Benchmark-Aufgabe auf derselben
GGUF danach `POST /api/moe` mit `{"task_id":"study-notes"}` am lokalen Gateway
ausführen und die Run-ID von B aus `runs/moe/` übernehmen. Der Live-Chat speichert
keine Benchmarks. Auf dem Host exakt dieselbe GGUF-Revision, dasselbe
Kontextlimit und die jeweils belegte Karte prüfen. Dann A und B aufnehmen:

```bash
python3 scripts/record-moe-gpu-only.py --task study-notes --context 8192 \
  --gpu-oom-log logs/moe-reference.log --out /tmp/moe-gpu-only.json
python3 scripts/compose-moe-reference.py --task study-notes \
  --a /tmp/moe-gpu-only.json --b-run <B-run-id>
```

`--context` muss dem getesteten Limit entsprechen. Der Composer übernimmt nur
vorhandene Messwerte; fehlende GPU-/Host-Speichermessungen bleiben leer. Ein
Timeout oder inkompatibler Loader ist kein GPU-Speicherfehler. Wenn A antwortet,
den erfolgreichen Lauf mit `--task study-notes` ohne `--gpu-oom-log` aufzeichnen.
