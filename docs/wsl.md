# Betrieb unter WSL2

Der Zielbetrieb nutzt Windows für Gateway und Strata; TriAttention läuft unter Linux/WSL2. Dieses Dokument beschreibt die lokale Entwicklungs- und Probenumgebung. Maßgeblich ist [windows.md](windows.md).

## Starten und stoppen

```bash
./scripts/start-lab-wsl.sh
./scripts/stop-lab-wsl.sh
```

Das Skript startet Sopro (Port 8091), OmniVoice (Port 8092) und das Gateway (Port 8000). TriAttention und Strata werden separat gestartet. Für den KV-Block OmniVoice pausieren und das Gateway mit `LAB_OMNI_DISABLED=1` starten; der Runner läuft über [setup-triattention-wsl.md](setup-triattention-wsl.md). Bereits laufende Dienste werden nicht doppelt gestartet. Logs und PIDs liegen in `logs/`.

Auf dem Windows-Host ist das Lab unter [http://localhost:8000/](http://localhost:8000/) erreichbar. Aus WSL heraus zeigt das Skript zusätzlich die WSL-IP an.

## Voraussetzungen

- NVIDIA-Treiber unter Windows, CUDA-Geräte in WSL sichtbar (`nvidia-smi`)
- TriAttention-Umgebung mit PyTorch/CUDA und der festgeschriebenen Modellrevision; der lokale Runner steht in [setup-triattention-wsl.md](setup-triattention-wsl.md) und muss vom Gateway unter `LAB_KV_RUNNER_URL` erreichbar sein
- Strata unter Windows oder im WSL-Linux-Pfad; auf diesem Rechner nach [setup-strata-wsl.md](setup-strata-wsl.md), im Gateway über `LAB_MOE_URL` gesetzt
- Virtuelle Umgebungen `.venv-sopro` und `.venv-omni` sowie `voice/reference.wav` und `voice/reference.txt` für TTS

Wichtige Variablen: `LAB_KV_RUNNER_URL`, `LAB_MOE_URL`, `LAB_MOE_EXPECTED`, `LAB_SOPRO_URL`, `LAB_OMNI_URL`, `LAB_HOST`, `LAB_PORT`, `LAB_RUNS_ROOT`.

## GPU-Trennung

`CUDA_VISIBLE_DEVICES` wird vor dem jeweiligen Prozess gesetzt. Für den KV-Referenzlauf darf nur eine 3090 sichtbar sein; OmniVoice läuft ohne eGPU im Voice-Fenster auf derselben Karte. Vor dem Wechsel den anderen Prozess beenden und freien VRAM prüfen.

`nvidia-smi` lieferte in diesem WSL-Setup unzuverlässige VRAM-Werte. Die App übernimmt Cache-/VRAM-Zahlen deshalb nur aus der Backend-Telemetrie; fehlende Werte bleiben leer.

## LAN-Zugriff

WSL2 arbeitet standardmäßig im NAT-Modus. Andere Geräte im LAN erreichen das Gateway erst nach einer Portweiterleitung auf dem Windows-Host. In einer administrativen PowerShell:

```powershell
$wslIp = (wsl hostname -I).Split()[0]
netsh interface portproxy add v4tov4 listenaddress=0.0.0.0 listenport=8000 connectaddress=$wslIp connectport=8000
New-NetFirewallRule -DisplayName "Agentic AI Lab 8000" -Direction Inbound -Protocol TCP -LocalPort 8000 -Action Allow -Profile Private
```

Nach einem Neustart von WSL ändert sich die IP. Dann die Portweiterleitung mit der neuen Adresse erneut setzen. Alternativ WSL über `%UserProfile%\.wslconfig` mit `networkingMode=mirrored` betreiben.

## Schnelltest

```bash
python3 -m unittest -v tests.test_lab
python3 scripts/load_probe.py --station tts --clients 1 --base http://127.0.0.1:8000
```
