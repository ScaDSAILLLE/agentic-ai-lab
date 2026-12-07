# Betrieb unter Windows 11

Betriebsplan für das ScaDS.AI Meetup am 7. Dezember 2026. **Die Textstationen beschreiben den Zielbetrieb.** Der Gateway-Code ist auf die neuen Adapter umgestellt. Die TTS-Befehle verwenden die vorhandenen Worker.

> Auf diesem Rechner läuft Strata im WSL2-Linux-Pfad über das offizielle Linux-Terminal. Die Einrichtung steht in [setup-strata-wsl.md](setup-strata-wsl.md). Der Windows-Installer bleibt die Zielvariante für einen reinen Windows-Betrieb.

| Gerät | Aufgabe | Belegung bei der Referenzmessung |
|---|---|---|
| RTX 3090 1, 24 GB | TriAttention mit Qwen3-8B unter Linux/WSL2 | Exklusiv für den KV-Versuch |
| RTX 3090 2, 24 GB | Strata mit Qwen4-35B-A3B unter Windows | Genau eine GPU und eine Inferenzkonfiguration je Lauf |
| Optionale 16-GB-eGPU | OmniVoice unter Windows | Eigenes CUDA-Gerät |
| CPU, 128 GB System-RAM | Sopro, Gateway und Strata-Hostspeicher | TTS-Referenz und Strata-Offload zeitversetzt messen |

Ohne eGPU läuft OmniVoice im Voice-Block auf GPU 1. Vor dem KV-Referenzlauf den Worker beenden und freien VRAM prüfen. Vor dem nächsten Voice-Block den KV-Prozess beenden und OmniVoice erneut aufwärmen. Im privaten Workshop-LAN ist nur das Gateway erreichbar.

## 1. Host und Modelle vorbereiten

Python 3.11 x64 für Gateway und TTS installieren. Windows-NVIDIA-Treiber und WSL2 aktualisieren. Unter WSL den CUDA-Zugriff über den Windows-Treiber herstellen. CUDA-Abhängigkeiten für TriAttention separat in Linux installieren. Wenn die Probe auf WSL2 scheitert, denselben Runner auf einem vorbereiteten Linux-Host betreiben oder die aufgezeichnete Messreihe verwenden. [NVIDIA CUDA on WSL](https://docs.nvidia.com/cuda/wsl-user-guide/)

```powershell
nvidia-smi --query-gpu=index,name,uuid,pci.bus_id,memory.total,memory.free --format=csv
wsl --list --verbose
New-Item -ItemType Directory -Force models,voice,runs | Out-Null
```

GPU-Index, UUID und Zuordnung im jeweiligen Backend-Log protokollieren. GPU-Indizes aus Windows und WSL am tatsächlichen CUDA-Gerät abgleichen. Eine zweite erkannte 3090 darf im Strata-Referenzlauf keine Modellgewichte übernehmen. Modelle, Wheels und Messungen vorab auf SSD laden. Strata benötigt je nach Paket mehrere zehn GB, zusätzlich zur Referenz-GGUF. WSL-Modellcache bevorzugt im Linux-Dateisystem ablegen. Softwareversionen, Modelldateien und Revisionen oder SHA-256 im Laufmanifest festhalten.

## 2. Text-Backends und Referenzläufe

### GPU 1 · TriAttention

Qwen3-8B dient als dokumentierter Forschungspunkt. Python-Umgebung, PyTorch/CUDA, TriAttention-Commit, Attention-Kernel, Modellrevision und zugehörige Offline-Kalibrierung vorab festschreiben. In WSL mit genau einer sichtbaren RTX 3090 starten und Modellplatzierung sowie freien Speicher beim Smoke-Test prüfen. Bei BF16 ca. 16 GB für Gewichte einplanen, mit zusätzlicher Reserve für KV, Prefill und Compute. Jede Änderung des Zahlenformats gilt für alle Varianten. [TriAttention-Reproduktion](https://github.com/WeianMao/triattention/blob/main/docs/reproduction.md)

- Upstream-Einstieg: `python scripts/cli.py run-one --model Qwen3-8B --dataset aime25 --method fullkv` bzw. `--method triattention --budget 3072` oder `--method triattention --budget 2048`.
- Für den Workshop dieselben fixierten Aufgaben aus demselben Split in beiden Läufen benutzen. Der vollständige Paper-Lauf mit mehreren Budgets ist ein separater Batchjob.
- Der Gateway bindet den Runner über den Adapter `backends.TriAttentionBackend` an. Der Runner läuft unter `LAB_KV_RUNNER_URL` mit `/health` und `/run`. Der Vertrag steht in [apps/kv-cache/README.md](../apps/kv-cache/README.md).
- Der Adapter liefert Prompt-/Ausgabelänge, Decode-Rate, KV-Belegung, Evictions und die Zeitreihe. Er dokumentiert, ob das Budget Prompt-Einträge mitzählt. Prefix-Reuse ist für den Versuch deaktiviert.
- Live nur vorab ausgewählte Aufgaben laufen lassen. Mindestens eine muss lang genug sein, um beide Budgets zu überschreiten. Vor der Freigabe prüfen, dass in beiden TriAttention-Modi tatsächlich Eviction ausgelöst wurde. Eine Aufgabe mit kurzer Generierung eignet sich als Kontrolle.
- Bei WSL den vom Gateway tatsächlich erreichbaren Endpunkt testen. Der Runner bleibt für Teilnehmende unsichtbar und auf einen Job gleichzeitig begrenzt. Ohne verifizierten GPU- und Telemetriepfad bekommt die Station den Modus **Aufzeichnung**.

### GPU 2 · Qwen4-35B-A3B mit Strata

Die Unterstützung beginnt mit Strata 0.2.26. Für die Probe den Windows-Installer aus [0.2.28](https://github.com/Niko1221/Strata/releases/tag/v0.2.28) verwenden und den tatsächlich geladenen NVIDIA-Engine-Build im Manifest ablegen. 0.2.28 verweist für NVIDIA weiterhin auf `strata-q4-lite` 0.1.74; das Linux-Terminal installiert aktuell 0.1.75.1. 0.2.26 dokumentiert Tests auf einer RTX 3090.

```powershell
strata launch --help
strata launch
```

Im Launcher **Qwen4-35B-A3B**, zunächst **Balanced**, genau die zweite 3090, lokaler Zugriff, Port **8082**, **ein Slot** und **8.192 Kontexttokens als Startwert für die Probe** wählen. Vision, Loop und MTP beim Vergleich deaktivieren, falls geladen. Startlog, Adresse und Modell-ID sichern. Balanced ist laut Modellkarte für 24 GB empfohlen. Für ein klares Platzierungsbeispiel zusätzlich Ultra mit 28,08 GB vorbereiten, sofern die Vorprobe stabil ist. Das .strata-Paket und die separate PLE-Lookup-Datei gehören zusammen.

Für A/B dasselbe **Unsloth-GGUF mit allen Shards**, zum Beispiel UD-Q4_K_XL, samt den für den gewählten Build erforderlichen PLE-Dateien bereitstellen. In Strata dafür den GGUF-Pfad wählen. Eine Referenz-Engine erst verwenden, wenn sie die exakte Architektur laden kann und ihre Logs die angeforderte Platzierung belegen. Die PLE-Tabelle getrennt von den MoE-Gewichten bilanzieren. Die Größe aller Dateien auf SSD erlaubt für sich allein keine OOM-Aussage.

1. **A · GPU-only in der Referenz-Engine.** Angeforderte Platzierung, freien VRAM, Ergebnis und ggf. Fehlerphase protokollieren. Als OOM gilt ein reproduzierbarer Speicherfehler. Ein inkompatibler Loader oder stilles CPU-/WDDM-Ausweichen wird entsprechend vermerkt.
2. **B · Strata mit demselben GGUF.** Gleiche 3090, gleicher Prompt, Kontext, Slotzahl und Ausgabelimit. Log prüfen, welche Gewichte auf GPU und Host liegen und welche Offload-Werte die Engine wirklich liefert. Den vorherigen Engine-Prozess beenden und freigegebenen VRAM prüfen.
3. **Optional · Referenz-Engine mit Host-Offload.** Derselbe GGUF-Lauf mit kontrolliertem Offload, sofern unterstützt. Erst dieser erfolgreiche Vergleich liefert eine Referenz für einen möglichen Durchsatzvorteil. Balanced oder Ultra sind zusätzliche Strata-Demos mit eigener Quantisierung.

Bei einem erfolgreichen Lauf VRAM, Prozess-RAM, Zeit bis zum ersten Token, Decode-Tokens/s und Ergebnis notieren. Gerätespeicher und Prozessdaten mit ihrer Herkunft beschriften. Ein aufgezeichneter OOM genügt für den Workshop. Teilnehmende starten weder GPU-only-Fehlerläufe noch Engine-Neustarts.

Der Gateway prüft vor dem Live-Modus, ob `/v1/models` tatsächlich eine Strata-/Qwen4-ID meldet. Ein llama.cpp-Server mit Qwen3-30B wird als falsches Backend abgewiesen. `LAB_MOE_EXPECTED=strata,qwen4` steuert diese Prüfung.

## 3. Sopro und OmniVoice parallel starten

Nehmt eine saubere, eingesprochene **deutsche WAV-Aufnahme von etwa 6–10 Sekunden** mit Einwilligung der sprechenden Person auf. Speichert sie als `voice/reference.wav` und die wortgetreue Transkription als UTF-8 in `voice/reference.txt`. Beide Modelle verwenden dieselbe Aufnahme. Sopro benötigt für diesen Betriebsmodus das Audio. OmniVoice erhält zusätzlich den Text, damit der Worker kein ASR-Modell zur Transkription laden muss.

```powershell
py -3.11 -m venv .venv-sopro
py -3.11 -m venv .venv-omni
.\.venv-sopro\Scripts\python.exe -m pip install torch==2.9.1 torchaudio==2.9.1 --index-url https://download.pytorch.org/whl/cpu
.\.venv-omni\Scripts\python.exe -m pip install torch==2.9.1 torchaudio==2.9.1 --index-url https://download.pytorch.org/whl/cu126
.\.venv-sopro\Scripts\python.exe -m pip install -r apps/tts/requirements-sopro.txt
.\.venv-omni\Scripts\python.exe -m pip install -r apps/tts/requirements-omnivoice.txt
.\.venv-omni\Scripts\python.exe -c "import torch; print(torch.cuda.is_available())"
```

Beide Worker in getrennten PowerShell-Tabs starten. Beim ersten Start laden die Pakete die Gewichte. Beide Worker bereiten die Voice-Referenz vor und führen vor der Bereitschaftsmeldung einen Warm-up durch. Versucht den zweiten Start bei der Probe mit `$env:HF_HUB_OFFLINE = '1'`, um den lokalen Modellcache für den Veranstaltungstag zu prüfen.

```powershell
# Tab Sopro
.\.venv-sopro\Scripts\python.exe apps/tts/worker.py sopro --port 8091 --threads 4

# Tab OmniVoice. UUID der eGPU einsetzen. Ohne eGPU GPU 1 im Voice-Zeitfenster verwenden.
$env:CUDA_DEVICE_ORDER = 'PCI_BUS_ID'
$env:CUDA_VISIBLE_DEVICES = 'GPU-UUID-DER-ERSTEN-3090'
.\.venv-omni\Scripts\python.exe apps/tts/worker.py omnivoice --port 8092
```

Mit `--model <lokaler-Snapshot>` kann der jeweilige Worker von einem vorbereiteten Pfad laden. Sopro verwendet standardmäßig CPU-Float32; `--int8` quantisiert die autoregressiven Gewichte. Wählt und dokumentiert **einen** CPU-Modus für beide Sopro-Messläufe. Profiliert bei starkem parallelen MoE-Offload auch die Sopro-Threadzahl. Auf einem separaten, freigegebenen Workshop-Host können Worker mit `--host <LAN-IP>` starten. Setzt am Gateway dann `LAB_SOPRO_URL` bzw. `LAB_OMNI_URL` auf die entsprechende Adresse und begrenzt den Zugriff auf das Workshop-Netz.

## 4. LAN-Frontend und Probe

Im Gateway-Tab die LAN-IP aus `ipconfig` ablesen und den Host damit starten. Die TTS-Routen laufen unverändert.

```powershell
$env:LAB_KV_RUNNER_URL = 'http://<WSL-IP>:8093'
$env:LAB_MOE_URL = 'http://127.0.0.1:8082'
$env:LAB_MOE_PLACEMENT = 'Strata Balanced · GPU 2 + Host-RAM + PLE'
py -3.11 server.py --host 192.168.1.20 --port 8000
```

Der KV-Runner stellt `/health` und `/run` bereit; der Gateway-Adapter erwartet die festen Aufgaben `aime25-01` und `aime25-11` sowie die Profile `full` und `2048`. Der Strata-Adapter prüft `/health`, `/v1/models` und die Modell-ID, bevor er „Live“ anzeigt.

Von einem zweiten Gerät `http://<LAN-IP>:8000/` öffnen. Bei einem Verbindungsfehler Netzwerkprofil, gezielte eingehende Freigabe für TCP 8000 und Client-Isolation prüfen. Backends lokal binden, auch wenn Windows und WSL getrennte Prozesse ausführen. Backend-Schlüssel bleiben im Gateway.

Nach Umstellung der Text-Payloads zuerst `kv` und `moe` einzeln mit einem Client proben. Den gemischten `all`-Test mit einem und fünf Clients für den geplanten Parallelbetrieb nutzen. Ohne eGPU den Wechsel zwischen Voice- und Text-Zeitfenster mit fünf Browsern proben.

```powershell
py -3.11 scripts/load_probe.py --station tts --clients 1 --base http://192.168.1.20:8000
py -3.11 scripts/load_probe.py --station tts --clients 5 --base http://192.168.1.20:8000
py -3.11 scripts/load_probe.py --station kv --clients 1 --base http://192.168.1.20:8000
py -3.11 scripts/load_probe.py --station moe --clients 1 --base http://192.168.1.20:8000
```

Referenzmessungen bei exklusiver Nutzung, Lasttests separat. Modelldownloads abschließen und den Ablauf mit abgeschaltetem Internet proben. Vollständige Audioausgabe und Ladezeiten auf echten Teilnehmergeräten prüfen. Vor Ort je GPU nur einen Live-Vergleich zulassen und weitere Gruppen mit derselben Aufzeichnung arbeiten lassen.

| Symptom | Prüfung |
|---|---|
| TriAttention zeigt keinen Effekt | Kalibrierung und aktiven Modus im Log prüfen. Lauf muss das Budget überschreiten. Intern belegte KV-Blöcke bzw. tatsächlich gehaltene Einträge prüfen. Vorreservierter Geräte-VRAM kann gleich bleiben. |
| Strata nutzt beide 3090 | Geräteauswahl, CUDA-Zuordnung und tatsächliche Platzierung im Log prüfen. |
| GPU-only startet trotz Erwartung | GPU-/Host-Platzierung und freien VRAM prüfen und Ergebnis übernehmen. Das Demo-Ziel bleibt die beobachtete Speichergrenze. |
| GPU-only meldet Formatfehler | Referenz-Build und Modellrevision prüfen. Den Versuch als inkompatibel kennzeichnen. |
| CUDA-OOM bei OmniVoice | VRAM inklusive Windows-Desktop prüfen. KV-Prozess beenden oder auf eGPU wechseln. |
| TTS offline | Worker-Log, WAV-/Transkriptpfade, lokalen Modellcache und Warm-up prüfen. |
| Ton stockt | Erste empfangene Audiodaten und geschätzten Wiedergabestart prüfen. Die fertigen WAV-Dateien zusätzlich anhören. |
