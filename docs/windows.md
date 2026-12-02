# Betrieb unter Windows 11

Das Setup ist für eine Dual-RTX-3090-Workstation mit 128 GB RAM ausgelegt. Die Standardbelegung ist **eine 3090 für KV und OmniVoice**, **eine 3090 für MoE** und **Sopro auf CPU**. Die optionale 16-GB-eGPU kann OmniVoice übernehmen. Die beiden 3090 werden einzeln adressiert. Für die Referenzmessungen braucht jede Karte eigene VRAM-Reserve für Kontext, Compute-Buffer und eventuelle Desktop-Last.

## 1. Host vorbereiten

Installiert Python 3.11 x64 und einen aktuellen NVIDIA-Treiber. Alle folgenden Befehle laufen vom Repo-Hauptordner. Legt für Modelle und Programme freien Platz auf einer SSD bereit.

```powershell
nvidia-smi --query-gpu=index,name,uuid,pci.bus_id,memory.total --format=csv
New-Item -ItemType Directory -Force models,voice,runs | Out-Null
```

Ladet aus demselben [llama.cpp-Release](https://github.com/ggml-org/llama.cpp/releases) **Windows x64 (CUDA 12)** und die zugehörigen **CUDA 12.4 DLLs**. Entpackt beide in denselben Ordner. Tragt unten den tatsächlichen Pfad ein. Die `--help`-Ausgabe muss `--moe-cache-mib` enthalten. Notiert den Release-Tag aus `--version` und verwendet den Build für alle Messungen.

```powershell
$llama = 'C:\Tools\llama.cpp\llama-server.exe'
& $llama --version
& $llama --help | Select-String 'moe-cache-mib|n-cpu-moe|cache-ram'
```

Ladet je eine GGUF-Datei in `models/`.

| Datei | Quelle |
|---|---|
| `Qwen3-4B-Q4_K_M.gguf` | [Qwen3-4B-GGUF](https://huggingface.co/Qwen/Qwen3-4B-GGUF) |
| `Qwen3-30B-A3B-Q4_K_M.gguf` | [Qwen3-30B-A3B-GGUF](https://huggingface.co/Qwen/Qwen3-30B-A3B-GGUF), 18,6 GB |

Die Dateien lassen sich im Browser laden. Für die Probe Modellrevision oder SHA-256 notieren, etwa mit `Get-FileHash .\models\Qwen3-30B-A3B-Q4_K_M.gguf`.

## 2. Text-Backends starten

Je einen PowerShell-Tab öffnen. Dieselben vollständigen GPU-UUIDs aus `nvidia-smi` in den jeweiligen Tabs einsetzen. Das Skript setzt `CUDA_VISIBLE_DEVICES` pro Prozess. Lokale Backends binden an Loopback.

**GPU 1 · KV-Cache**

```powershell
$llama = 'C:\Tools\llama.cpp\llama-server.exe'
$gpuKv = 'GPU-UUID-DER-ERSTEN-3090'
.\scripts\start-llama.ps1 -Mode kv -Server $llama -Model .\models\Qwen3-4B-Q4_K_M.gguf -Gpu $gpuKv
```

**GPU 2 · MoE**

```powershell
$llama = 'C:\Tools\llama.cpp\llama-server.exe'
$gpuMoe = 'GPU-UUID-DER-ZWEITEN-3090'
.\scripts\start-llama.ps1 -Mode moe-cache -Server $llama -Model .\models\Qwen3-30B-A3B-Q4_K_M.gguf -Gpu $gpuMoe -OffloadLayers 24 -ExpertCacheMiB 4096
```

24 Layer und 4.096 MiB sind Startwerte für die Probe. Prüft die tatsächlich im VRAM/RAM platzierten Gewichte im Startlog. Falls C nicht passt, reduziert zunächst die Cachegröße. Für A/B/C und optionalen Routing-Export siehe [MoE-Anleitung](../apps/moe-strata/README.md). Der Gateway-Tab verwendet `$env:LAB_MOE_MODE = 'cache'` als Standard. Für ein anderes Live-Backend vor dem Gateway-Start `gpu` oder `ram` setzen.

## 3. Sopro und OmniVoice parallel starten

Nehmt eine saubere, eingesprochene **deutsche WAV-Aufnahme von etwa 6–10 Sekunden** mit Einwilligung der sprechenden Person auf. Speichert sie als `voice/reference.wav` und die wortgetreue Transkription als UTF-8 in `voice/reference.txt`. Ein Beispieltext wäre „Guten Morgen. Ich lese heute die Meldungen der Leitstelle vor und bestätige anschließend die Übergabe an die nächste Schicht.“ Beide Modelle verwenden dieselbe Aufnahme. Sopro benötigt für diesen Betriebsmodus das Audio. OmniVoice erhält zusätzlich den Text, damit der Worker kein ASR-Modell zur Transkription laden muss.

Einmalig zwei virtuelle Umgebungen anlegen. Die Torch-Pakete werden für CPU bzw. CUDA aus den jeweiligen offiziellen Indizes installiert.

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

# Tab OmniVoice. UUID der KV-GPU oder, falls vorhanden, der eGPU einsetzen.
$env:CUDA_DEVICE_ORDER = 'PCI_BUS_ID'
$env:CUDA_VISIBLE_DEVICES = 'GPU-UUID-DER-ERSTEN-3090'
.\.venv-omni\Scripts\python.exe apps/tts/worker.py omnivoice --port 8092
```

Mit `--model <lokaler-Snapshot>` kann der jeweilige Worker von einem vorbereiteten Pfad laden. Sopro verwendet standardmäßig CPU-Float32; `--int8` quantisiert die autoregressiven Gewichte. Wählt und dokumentiert **einen** CPU-Modus für beide Sopro-Messläufe. Profiliert bei starkem parallelen MoE-Offload auch die Sopro-Threadzahl. Auf einem separaten, freigegebenen Workshop-Host können Worker mit `--host <LAN-IP>` starten. Setzt am Gateway dann `LAB_SOPRO_URL` bzw. `LAB_OMNI_URL` auf die entsprechende Adresse und begrenzt den Zugriff auf das Workshop-Netz.

## 4. LAN-Frontend und Probe

Im Gateway-Tab die LAN-IP aus `ipconfig` ablesen und den Host damit starten.

```powershell
$env:LAB_MOE_MODE = 'cache'
py -3.11 server.py --host 192.168.1.20 --port 8000
```

Öffnet `http://<LAN-IP>:8000/` von einem zweiten Gerät im gleichen Netz. Prüft bei Nichterreichbarkeit das aktive Netzwerkprofil, eine gezielte eingehende Freigabe für TCP 8000 und die Client-Isolation im WLAN. Das Gateway ist für ein privates Workshop-LAN gedacht. Die Backends brauchen auf dem Haupthost keine eingehenden Freigaben.

Sobald alle vier Dienste bereit sind, startet erst einen Einzelversuch und dann die gewünschte Gleichzeitigkeit.

```powershell
py -3.11 scripts/load_probe.py --station all --clients 1 --base http://192.168.1.20:8000
py -3.11 scripts/load_probe.py --station all --clients 5 --base http://192.168.1.20:8000
```

Ein Client bei `all` schickt je eine Anfrage an KV, MoE, Sopro und OmniVoice. Die Ausgabe enthält Ende-zu-Ende-Zeiten aus Sicht des Testclients. Folgt mit fünf echten Browsern, damit WLAN und Audioausgabe in der Probe mitgeprüft werden. Wenn die Arbeit an einer Station zu lange in der Warteschlange bleibt, kürzt dort den Kontext bzw. den Sprechtext oder startet Gruppen zeitversetzt. Im MoE-Teil lassen sich aufgezeichnete A/B/C-Läufe und das Replay unabhängig vom Live-Job auswerten.

### Schnell prüfen

| Symptom | Prüfung |
|---|---|
| KV-Cache bleibt leer | `/slots` und Build prüfen. In der App Request-ID **nach** dem Handbuch wählen. Cold-Run muss 0 und Warm-Run einen langen Prefix ausweisen. |
| MoE-Cache fehlt | Auf `--moe-cache-mib` in `--help` und die Cache-Allokation im Startlog achten. B und C mit demselben `-OffloadLayers` starten. |
| CUDA-OOM bei OmniVoice | VRAM inklusive Windows-Desktop- und KV-Last prüfen. Falls nötig zur eGPU bzw. auf einen separaten GPU-Host umziehen. |
| TTS offline | Worker-Terminal auf Download, WAV-/Transkriptpfad und CUDA-Fehler prüfen. Seite nach dem Warm-up neu laden. |
| TTS leise oder unterbrochen | WAV-Referenz und Kopfhörer prüfen. Bei direkt gestreamtem Audio können verspätete Chunks Lücken verursachen. Die fertige Datei lässt sich in beiden Karten anhören. |
