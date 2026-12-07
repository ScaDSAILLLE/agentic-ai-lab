# Test-Fixtures

Diese Pakete sind **keine Hardwaremessungen**. Sie halten die Oberfläche und die API-Tests ohne GPU lauffähig. Jedes Manifest trägt `kind: "preview"`, `origin: "fixture"` und `reference_eligible: false`.

Neu erzeugen:

```bash
python3 scripts/make_preview_runs.py
```

Echte Messungen gehören nach `runs/` und werden von der App bevorzugt geladen. Die Fixtures dürfen nicht als Referenz für Workshop-Entscheidungen verwendet werden.
