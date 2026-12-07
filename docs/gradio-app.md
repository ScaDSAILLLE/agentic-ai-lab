# Gradio-Oberfläche · lokaler Start und Share

Die Gradio-App ist eine zusätzliche Oberfläche für die drei getesteten
Stationen. Sie startet keine Modelle und keine Worker. Der bestehende Gateway
muss laufen. Geprüfte Gradio-Version: **6.22.0** (Lockfile im Ordner).

## Windows/WSL

Im WSL-Terminal aus dem Repo-Hauptordner:

```bash
# Einmalig: Abhängigkeiten der Gradio-App (eigene Umgebung, Gradio 6.22.0)
cd gradio_app
uv sync
cd ..

# Backends und Gateway wie bisher starten
./scripts/start-lab-wsl.sh
./scripts/start-triattention-wsl.sh

# Gradio lokal starten
./scripts/start-gradio-wsl.sh
```

Lokal öffnen: <http://127.0.0.1:7860>.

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

- Ein gemeinsamer Gradio-Ausführungsplatz für Live-Läufe. Ein zweiter Live-Lauf
  wartet; Aufzeichnungen und Worker-Status bleiben lesbar.
- **Stoppen** trennt den Gradio-Messstrom. Der Lauf kann im Gateway/Worker bis
  zum nächsten Messpunkt weiterlaufen; die Warteschlange bleibt auf einen
  Live-Platz begrenzt.
- OmniVoice und TriAttention teilen sich GPU 0. Vor einem Sprachblock
  `./scripts/stop-triattention-wsl.sh` ausführen und OmniVoice über
  `./scripts/start-lab-wsl.sh` starten lassen.
- Die festen Aufgaben-IDs und Profile stehen in `gradio_app/README.md`; freie
  Dateipfade oder Modellwechsel gibt es in der Oberfläche nicht.

## Tests

```bash
cd gradio_app
uv sync --extra dev
uv run pytest
```
