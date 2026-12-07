# TriAttention in WSL einrichten

Diese Anleitung beschreibt den lokalen Live-Runner für die KV-Station. Er nutzt **vLLM 0.18.0** und TriAttention auf einer RTX 3090. Die Station zeigt **Full Attention gegen eine TriAttention-Konfiguration mit 2.048 KV-Einträgen**; der Eviction-Verlauf macht sichtbar, wie der Cache begrenzt wird. Zwei TriAttention-Budgets werden bewusst nicht gegeneinander gestellt.

## Voraussetzungen

- WSL2 mit NVIDIA-Treiber, eine freie RTX 3090 (`GPU 0`).
- Python 3.11 über `uv`, ca. 25 GB freier Platz für Modell und Umgebung.
- **OmniVoice pausieren**, solange TriAttention auf GPU 0 läuft. Sopro kann auf der CPU weiterlaufen.
- Strata läuft auf GPU 1 weiter; bei Host-RAM-Engpass nur für den KV-Lauf pausieren.

Der Runner startet pro Variante einen isolierten vLLM-Prozess. Das ist nötig, weil TriAttention sein KV-Budget beim Prozessstart liest. Ein Live-Lauf startet deshalb Full Attention und TriAttention nacheinander.

## Installation

```bash
./scripts/setup-triattention-wsl.sh
```

Das Skript pinnt:

- TriAttention: `ee5e2f853489fa8139ec3ad75e4f1ef2e11e6ce8`
- vLLM: `0.18.0`
- Qwen3-8B: HuggingFace-Revision `b968826d9c46dd6066d109eabc6255188de91218`
- Kalibrierung: `triattention/calibration/for_aime25_experiment/qwen3_8b.pt`

Der Patch `scripts/patches/triattention-vllm018-state.patch` verhindert, dass ein einmaliger Dedup-Skip alle späteren Evictions blockiert. Ohne den Patch bleibt der Cache nach der ersten Eviction oberhalb des Budgets.

vLLM 0.19.0 wird **nicht** verwendet: Die TriAttention-Integration erwartet an mehreren Stellen die `CpuGpuBuffer`-Schnittstelle aus 0.18; 0.19 stellt `positions`/`seq_lens` als Tensoren bereit.

Für Triton wird ein C-Compiler benötigt. Auf diesem Host fehlt `gcc`; das Skript legt deshalb Zig 0.15.2 als `~/tools/zig` und `~/tools/zig-cc` an. Der Wrapper übersetzt `-l:libcuda.so.1` auf die WSL-CUDA-Bibliothek.

## Starten

```bash
./scripts/start-triattention-wsl.sh
```

Das Skript pausiert OmniVoice, startet den Runner auf `127.0.0.1:8093` und prüft `/health`. Danach das Gateway mit KV-Ziel neu starten:

```bash
LAB_OMNI_DISABLED=1 ./scripts/start-lab-wsl.sh
```

`LAB_OMNI_DISABLED=1` ist wichtig: Sonst würde das Gateway OmniVoice wieder auf GPU 0 starten und mit vLLM kollidieren.

## Live-Lauf

In der UI **KV-Cache** öffnen, die lange Aufgabe `aime25-11` wählen und **Live-Lauf starten**. Der Runner misst:

1. Full Attention ohne Budget.
2. TriAttention mit 2.048 Einträgen und Eviction-Verlauf.

Die HTML-Seite zeigt danach:

- Full-Attention-Kurve und TriAttention-Kurve,
- Budgetlinie,
- schraffierte Fläche für den gesparten Cache,
- Eviction-Verlauf mit „vorher → nachher“,
- Prompt-/Ausgabetokens, Decode-Rate und Antwortstatus.

Die X-Position der Evictions wird aus dem Scheduler-Schritt abgeleitet. Die Vorher-/Nachher-Zahlen kommen direkt aus dem TriAttention-Event-Log; sie sind keine Schätzung.

## Health und Quellen

```bash
curl -fsS http://127.0.0.1:8093/health | python3 -m json.tool
curl -fsS http://127.0.0.1:8000/api/kv/data | python3 -m json.tool
```

Manifest, Ergebnisse, Zeitreihen und Logs liegen unter `runs/kv/<run_id>/`. Die Quelle enthält vLLM-Version, TriAttention-Commit, Modellpfad, Statistikdatei, GPU und Prefix-Reuse-Status.

## Stoppen und Voice zurückholen

```bash
./scripts/stop-triattention-wsl.sh
./scripts/start-lab-wsl.sh
```

Der zweite Befehl startet OmniVoice wieder, ohne den bereits laufenden Gateway zu duplizieren. Der Gateway bleibt mit KV-Ziel konfiguriert; ist der Runner gestoppt, zeigt die KV-Station wieder Aufzeichnung/Vorschau.

## Grenzen

- Ein einzelner Lauf ist kein Trefferquoten-Nachweis. Die lange AIME25-Aufgabe kann mit 8.192 Ausgabetokens abschneiden; die Station zeigt den Status „abgeschnitten“ statt eines erfundenen Ergebnisses.
- Vorreservierter VRAM ist keine Cache-Belegung. Die App zeigt gehaltene KV-Einträge aus dem TriAttention-Log.
- Prefix-Reuse ist aus. Das Budget zählt Prompt und Ausgabe.
- Wenn vLLM/TriAttention nicht aktiv wird oder keine Eviction liefert, bleibt die Station auf Aufzeichnung; es wird kein Live-Erfolg vorgetäuscht.
