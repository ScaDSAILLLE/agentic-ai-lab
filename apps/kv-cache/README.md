# TriAttention · KV-Budget

Die Station vergleicht Qwen3-8B mit **Full Attention** und **einer TriAttention-Konfiguration mit 2.048 KV-Einträgen**. Der Live-Runner läuft unter Linux/WSL2 und wird vom Gateway über `LAB_KV_RUNNER_URL` angesprochen. Die Station zeigt den Eviction-Verlauf; ein Vergleich zweier TriAttention-Budgets wäre eine Budget-Optimierung, nicht die Demonstration des Mechanismus.

## Adaptervertrag

Der Runner stellt bereit:

- `GET /health` → `{"ok": true, "model": "Qwen3-8B", "detail": …}`
- `POST /run` mit `{"task": {…}, "variant": {"id": "full|2048", "method": "fullkv|triattention", "budget_tokens": null|2048}}`

Die Antwort enthält Status, Prompt-/Ausgabelänge, Decode-Rate, KV-Einheit, Peak-Belegung, Evictions, den Eviction-Verlauf (`events`), Zeitreihe, Antwort und Fehler. Die App zeigt Budget, tatsächliche Belegung und jeden Eingriff getrennt. Prefix-Reuse ist ausgeschaltet; das Budget zählt Prompt und Ausgabe.

## Aufgaben

`workshop_tasks.py` fixiert zwei AIME25-Aufgaben aus demselben Split: eine kurze Kontrolle (`aime25-01`) und eine lange Generierung (`aime25-11`). Beide Varianten verwenden denselben Prompt und dieselben Samplingbedingungen. Ein einzelner Lauf ist kein Trefferquoten-Nachweis.

## Aufzeichnung

Ein verifizierter Lauf liegt als Messpaket unter `runs/kv/<run_id>/`:

```text
manifest.json   Zeitpunkt, Hardware, Engine, Commit, Sampling, Aufgaben, Status
results.json    Ergebnis je Aufgabe und Variante
series.json     KV-Belegung über generierte Tokens
logs.txt        relevante Backend-Ausgaben
```

`runs/` ist gitignored. Die UI lädt den neuesten Lauf. Fehlt er, wird eine Testvorschau aus `fixtures/kv/` angeboten und klar als nicht referenzfähig markiert.

## Live starten

```bash
./scripts/start-triattention-wsl.sh
LAB_OMNI_DISABLED=1 ./scripts/start-lab-wsl.sh
```

Der Runner startet vLLM pro Variante isoliert auf GPU 0. OmniVoice muss für diesen Block pausiert bleiben; danach `./scripts/start-lab-wsl.sh` ohne `LAB_OMNI_DISABLED` ausführen. Der Live-Runner nutzt vLLM 0.18.0, den TriAttention-Commit aus dem Startskript und die modellspezifische AIME25-Kalibrierung.

## Grenzen

Fehlende Zeitreihen oder Eviction-Zahlen bleiben leer. Vorreservierter VRAM ist keine Cache-Belegung. Der Paper-Wert (40,8 % bei 3.072, 32,9 % bei 2.048) ist keine lokale Messung. Die X-Position der Evictions wird aus dem Scheduler-Schritt abgeleitet; die Entfernt-Zahlen stammen direkt aus dem Backend-Log.
