# Gradio-Oberfläche · lokaler Start und Share

Die Gradio-App ist eine zusätzliche Oberfläche für die drei getesteten
Stationen. Sie startet keine Modelle und keine Worker. Der bestehende Gateway
muss laufen. Geprüfte Gradio-Version: **6.22.0** (Lockfile im Ordner).

## Windows/WSL

Im WSL-Terminal aus dem Repo-Hauptordner:

```bash
# Einmalig: Abhängigkeiten der Gradio-App (eigene Umgebung, Gradio 6.22.0)
cd gradio_app
uv sync --locked
cd ..

# Backends und Gateway wie bisher starten
./scripts/start-lab-wsl.sh
./scripts/start-triattention-wsl.sh

# Gradio lokal starten
./scripts/start-gradio-wsl.sh
```

Lokal öffnen: <http://127.0.0.1:7860>.

Nach einem Update Gateway und Gradio neu starten, damit der Gateway die
Strata-Workshop-Referenz und `/api/moe/chat` kennt. Die Modelle
und Worker verwenden weiter die bestehenden Startabläufe.

Der Gradio-Start prüft nur den Gateway. Wenn TriAttention noch nicht läuft,
bleiben Aufzeichnungen und Strata bedienbar; die Live-Aktion meldet den Fehler.

## Share-Modus

```bash
cd gradio_app
uv run app.py --share
```

Gradio gibt einen temporären `*.gradio.live`-Link aus. Gateway, Runner, Worker,
Sprachreferenz, Modelle und interne Logs bleiben auf dem Host. Nur die
Gradio-Oberfläche wird über den Tunnel erreichbar.

Mit Zugangsschutz:

```bash
LAB_GRADIO_AUTH='workshop:geheim' uv run app.py --share
```

Der Share-Link muss vor dem Workshop mit einem zweiten Gerät getestet werden.
Gradio-Share ist ein Tunnel, kein Modell-Deployment: Auf einem anderen Host
braucht es dieselben GPU-Backends, wenn Live-Läufe funktionieren sollen.

## Betriebsregeln

- Ein gemeinsamer Gradio-Ausführungsplatz für KV-Live-Messung, Strata-Chat und
  beide TTS-Worker. Bis zu fünf weitere Anfragen warten; das Limit kann mit
  `LAB_GRADIO_QUEUE_SIZE` reduziert werden. Aufzeichnungen bleiben lesbar.
- Der Chat nutzt nur Text (800 Zeichen je Nutzernachricht, begrenzter Verlauf,
  höchstens 384 neue Tokens pro Antwort) und wird nicht als Messpaket gespeichert.
  Das gemeinsame TTS-Textfeld akzeptiert bis zu 500 Zeichen. Für vorbereitete
  WAVs siehe [Aufnahme und Freigabe](../gradio_app/README.md).
- OmniVoice und TriAttention teilen sich GPU 0. Vor einem Sprachblock
  `./scripts/stop-triattention-wsl.sh` ausführen und OmniVoice über
  `./scripts/start-lab-wsl.sh` starten lassen.
- Die festen Aufgaben-IDs und Profile stehen in `gradio_app/README.md`; freie
  Dateipfade oder Modellwechsel gibt es in der Oberfläche nicht.

## Tests

```bash
cd gradio_app
uv sync --locked --extra dev
uv run --locked pytest
```

Host-Abnahme: Die lange und kurze KV-Messung am Ziel-Gateway öffnen und
Abbrüche anhand der Manifeste prüfen. Für ein belegtes **GPU-only-OOM →
Strata antwortet** müssen GGUF-Revision, Prompt, Kontextlimit und Hardware
übereinstimmen, und der tatsächlich protokollierte Fehler muss ein
Speicherfehler sein. Die dokumentierte bisherige GPU-only-Probe kann antworten;
sie ist keine OOM-Aufzeichnung. Qwen4 über den Chat ansprechen und beide
TTS-Buttons mit identischem Text testen. Einen Worker testweise nicht starten
und den Share-Link auf einem zweiten Gerät öffnen.

Lokal geprüft: Gateway- und Gradio-Tests sowie Chromium mit 1366 × 768 und
390 × 844 gegen Test-Backends. Geprüft wurden der Aufgabenwechsel mit neuer
KV-Kurve, ein Chat über mehrere Nachrichten mit gemeinsamem Live-Slot,
die bedienbare Eingabe nach einer Queue-Ablehnung, Zugriff auf Aufzeichnungen
während eines Live-Laufs und beide TTS-Aktionen mit gleichem Text. Der Ausfall
eines Workers lässt den anderen bedienbar. Das ersetzt keine Host-Messung.
