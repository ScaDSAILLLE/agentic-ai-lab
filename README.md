# ScaDS.AI Agentic AI Performance Lab

Praxisstationen für den *Agentic AI Tech Deep Dive* am 7. Dezember 2026 mit Matthias Weiner. Teilnehmende öffnen eine LAN-Adresse und arbeiten im Browser. Die Inferenz läuft auf der Windows-11-Workstation und optional auf einem zweiten Host.

| Station | Experiment | Laufzeit |
|---|---|---|
| [KV-Cache](apps/kv-cache/README.md) | Identischer Zielprompt mit und ohne Prefix-Reuse. Danach eine wechselnde Request-ID vor das Handbuch schieben. | llama.cpp, Qwen3-4B, 3090 |
| [MoE & Strata](apps/moe-strata/README.md) | Gleiche Gewichte bei unterschiedlicher Platzierung. Im Routing-Replay ein VRAM-Budget setzen und die Cache-Regel bei einem Aufgabenwechsel prüfen. | llama.cpp, Qwen3-30B-A3B, 3090. Simulation im Browser. |
| [TTS](apps/tts/README.md) | Sopro und OmniVoice starten parallel. Anschließend Sopro-Streaming und vollständige Auslieferung mit demselben Text vergleichen. | Sopro v2 Turbo auf der CPU, OmniVoice auf CUDA |

## Lokal ansehen

Im Repo-Hauptordner mit Python 3.11:

```powershell
py -3.11 server.py
```

[http://127.0.0.1:8000](http://127.0.0.1:8000) öffnet das Lab. Navigation und MoE-Simulation mit synthetischem Routing funktionieren sofort. Für Live-Messungen die Backends nach der [Windows-Anleitung](docs/windows.md) starten.

## Meetup durchführen

- [Windows-Setup und LAN-Probe](docs/windows.md) enthält Modell-Downloads, GPU-Zuordnung, Voice-Referenz und Lasttest.
- [Moderation und Messprotokoll](docs/workshop.md) enthält Versuchskarten, einen Ablauf für 30 Minuten und Abnahmepunkte.
- [Quellen](docs/sources.md) enthält das Strata-Video, Projektdokumentation und Paper.

Modelle, private Sprachreferenz und lokale Messdaten liegen in den in `.gitignore` aufgeführten Pfaden. Die MoE-Ansicht kennzeichnet synthetisches Routing, Replay echter Routing-Daten, aufgezeichnete Referenzläufe und aktuelle Messungen.
