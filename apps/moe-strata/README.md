# MoE und Strata

Der Live-Backend-Server nutzt llama.cpp auf Port 8082. Die Browserstation `/moe-strata/` zeigt die aktuelle Konfiguration und kann Vorabmessungen und Routing-Traces laden. In der [Windows-Anleitung](../../docs/windows.md) steht das Host-Setup.

## A/B/C auf derselben 3090 aufnehmen

Jeweils `start-llama.ps1` mit `-Mode moe-gpu`, `-Mode moe-ram` oder `-Mode moe-cache` starten. Nach dem jeweiligen Lauf den Server mit Strg+C beenden und zur nächsten Konfiguration wechseln. Für RAM und Cache dieselbe Offload-Anzahl verwenden. Bei zu wenig VRAM A überspringen und mit B/C fortfahren. Für B/C sollte beim Start dieselbe Host-Platzierung geloggt werden.

Im zweiten Terminal pro gestartetem Modus einen Aufruf ausführen. Den GPU-Selektor und den tatsächlich verwendeten Build-Tag ersetzen.

```powershell
$gpuMoe = 'GPU-UUID-DER-ZWEITEN-3090'
$build = 'bxxxx'
py -3.11 scripts/moe_data.py record --gpu $gpuMoe --mode gpu --build $build --settings 'full GPU, c=2048'
py -3.11 scripts/moe_data.py record --gpu $gpuMoe --mode ram --build $build --settings 'n-cpu-moe=24, cache=0, c=2048'
py -3.11 scripts/moe_data.py record --gpu $gpuMoe --mode cache --build $build --settings 'n-cpu-moe=24, cache=4096, cpu-share=0, c=2048'
```

**Jeweils nur den Befehl für den gerade laufenden Server ausführen.** `--mode` beschriftet den Messdatensatz und schaltet den Server nicht um. Der Befehl speichert Median, Spanne, je fünf Einzelmessungen und Stichproben vom Geräte-VRAM in `benchmark.local.json`. `--model` kann die lokale Modellrevision oder den Hash als Teil der Beschreibung festhalten. `--out` erlaubt einen anderen Ausgabepfad. Das Gateway liest die Standarddatei bei Seitenaufruf. Für einen reinen Referenzlauf OmniVoice und andere Last auf derselben Karte herunterfahren.

## Optional echtes Expert-Routing aufnehmen

Das mitgelieferte Routing-Beispiel genügt für den Workshop. Wenn ihr echtes Routing zeigen wollt, zeichnet auf dem gleichen MoE-Modell und mit identischen B/C-Settings drei voneinander getrennte Traces im Cache-Modus auf. Startet für jeden Trace einen frischen Server mit `-Trace <Datei>`. Verwendet unterschiedliche `-Trace`-Pfade.

| Trace beim Serverstart | Mess-Szenario im zweiten Terminal |
|---|---|
| `-Trace runs/profile.trace` | `--scenario profil` |
| `-Trace runs/betrieb.trace` | `--scenario betrieb` |
| `-Trace runs/code.trace` | `--scenario code` |

Für jede dieser drei Aufnahmen genau einen kurzen Decode-Lauf auslösen. Beispiel für den Profil-Trace, die anderen Aufrufe ändern `--scenario`.

```powershell
py -3.11 scripts/moe_data.py record --gpu $gpuMoe --mode cache --build $build --scenario profil --warmups 0 --rounds 1 --out runs/trace-runs.json
```

Nach dem Beenden des dritten Servers die Dateien konvertieren. Das Replay übernimmt Single-Token-Expertzugriffe aus dem llama.cpp-MCT1-Format.

```powershell
py -3.11 scripts/moe_data.py trace --profile runs/profile.trace --betrieb runs/betrieb.trace --code runs/code.trace
```

`trace.local.json` enthält die Pfade durch die Experten und die abgeleiteten Gewichtsgrößen je Layer. Das Browser-Replay legt ein gemeinsames Speicherbudget zugrunde. Es zählt bei jedem Miss das Gewicht des Experten als potenziellen Transfer. LRU startet leer. Das feste Profil nutzt einen separat erhobenen Trace und zählt Vorladen außerhalb der Anfrage. Abgebildet werden Treffer, Nachladevolumen und Speicherbelegung. Der Trace vorab plus Umschalten im Browser lässt sich auch bei fünf Clients stabil vorführen.

## Strata einordnen

Das bestätigte Projekt ist [Niko1221/Strata](https://github.com/Niko1221/Strata). Strata kann Profile für Expert-Platzierung verwenden, diese adaptiv verändern und je nach Backend auf Host-RAM oder Modelldateien zurückgreifen. Die [Modellliste](https://github.com/Niko1221/Strata/blob/main/docs/MODELS.md) und die [Quantisierungsübersicht](https://github.com/Niko1221/Strata/blob/main/docs/QUANTS.md) sind die Referenz für native Unterstützung. Die App verlinkt das empfohlene [Strata-Video](https://www.youtube.com/watch?v=_QfCPDQx4mA).

Strata selbst, das llama.cpp-Backend und das Browser-Replay sind drei konkrete Implementierungen. In der Workshop-App dienen die echten llama.cpp-Läufe als Messung und das Replay zur Veranschaulichung eines Teils der Strata-Idee.
