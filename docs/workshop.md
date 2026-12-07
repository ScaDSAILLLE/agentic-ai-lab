# Agentic AI Performance Lab – Workshop-Konzept

Der persönliche KI-Assistent verbindet Arbeitsschritte, Werkzeuge und Sprache. Im Lab werden drei Entscheidungen untersucht. Jede Station zeigt Mechanismus, Messung, Grenzen und eine Entscheidungsregel. Der Windows-Betrieb steht in [windows.md](windows.md); auf diesem Rechner läuft Strata im WSL2-Linux-Pfad nach [setup-strata-wsl.md](setup-strata-wsl.md).

## Ablauf

Der Performanceblock ist auf 30 Minuten ausgelegt. Eine Person bedient den Versuch, eine zweite liest Messwerte und formuliert die Entscheidung.

| Zeit | Aufgabe | Ergebnis |
|---|---|---|
| 0–10 min | Cache-Druck: lange Full-Attention- und TriAttention-Messung, kurze Kontrolle und Paper vergleichen. | Speicherbedarf, Ausgabetempo und Antwortqualität getrennt einordnen. |
| 10–20 min | Qwen4 auf einer RTX 3090: lokale und veröffentlichte Messergebnisse lesen, Qwen4 im Chat ausprobieren. | Erklären, wie die Gewichte verteilt werden und was RAM, SSD und Quantisierung damit zu tun haben. |
| 20–30 min | Sprachausgabe: denselben Text mit Sopro und OmniVoice erzeugen und anhören. | Ersten Block und Syntheseende unterscheiden und die Aussprache anhand des Hörbeispiels beurteilen. |

Je Station: **2 Min. Einstieg, 4 Min. Versuch, 3 Min. Einordnung, 1 Min. Kernaussage**. KV und Strata aus den Aufzeichnungen starten; für TTS eine Aufnahme vorbereiten, falls die Live-Queue ausgelastet ist. Hardware-Zeitfenster und Queue siehe [Gradio-Betrieb](gradio-app.md).

## KV-Cache · Welche Teile der Generierung bleiben verfügbar?

Qwen3-8B generiert Token für Token. Der KV-Cache wächst mit. Full Attention behält jeden Eintrag; TriAttention bewertet Keys nach ihrer erwarteten Wichtigkeit und entfernt Einträge, sobald eingegriffen wird. Zwischen Eingriffen kann die gemeldete Belegung über dem Zielbudget von 2.048 liegen. Prefix-Reuse ist ausgeschaltet.

| Teilaufgabe | Handlung | Messwert |
|---|---|---|
| Lange Messung lesen | Höchstwerte und den ersten Cache-Eingriff in der Grafik finden. | KV-Einträge, Ausgabe-Token/s, Testende. |
| Kurze Kontrolle öffnen | Einordnen, wann das Budget keinen Unterschied macht. | Höchstwerte und Anzahl der Eingriffe. |
| Paper lesen | 3.072 und 2.048 Einträge einordnen. | Trefferquote und Durchsatz im veröffentlichten Benchmark. |

Darstellung: X-Achse generierte Tokens, Y-Achse gehaltene KV-Einträge; Budget und erster Eingriff sind markiert. Fehlende Telemetrie bleibt leer. Die Zahl der Cache-Einträge ist keine Messung des gesamten VRAM.

Paper: Bei 3.072 KV-Tokens 40,8 % auf AIME25 und 2,5× Durchsatz bei gleicher Trefferquote; bei 2.048 Tokens 32,9 %. Paper-Werte und lokale Decode-Raten werden getrennt beschriftet. [Projektseite](https://weianmao.github.io/tri-attention-project-page/) · [Paper](https://arxiv.org/abs/2604.04921) · [Implementierung](https://github.com/WeianMao/triattention)

## MoE · Was passt auf eine RTX 3090?

Qwen4-35B-A3B aktiviert pro Token nur einen Teil der Parameter. Die Laufzeit muss die benötigten Experten trotzdem verfügbar machen. Strata kann Gewichte zwischen GPU und Host platzieren.

| Teilaufgabe | Handlung | Messwert |
|---|---|---|
| Speicherbedarf | Dasselbe GGUF-Profil prüfen, das in beiden Engines läuft. | Gewichte, PLE-Tabelle, Kontext-/Laufzeitbedarf. Dateigröße ist keine GPU-Belegung. |
| Startversuch | Aufgezeichnete GPU-only-Probe öffnen und mit Strata vergleichen. | Startstatus, GPU-VRAM, Host-RAM, Platzierung, Fehlerphase. |
| Betrieb einordnen | Externe Messwerte lesen und Qwen4 im Chat ausprobieren. | Antwortbeginn und Ausgabetempo; zwischen unterschiedlichen Rechnern keinen direkten Faktor ableiten. |

A und B verwenden dieselbe Unsloth-UD-Q4_K_XL-GGUF. Durchsatzfaktoren brauchen zwei erfolgreiche Läufe unter vergleichbaren Bedingungen. Der Chat ist eine separate Demonstration mit dem warm geladenen Strata-Modell. [Strata 0.2.26](https://github.com/Niko1221/Strata/releases/tag/v0.2.26) · [Qwen4-Pakete](https://huggingface.co/strata-engine/Qwen4-35B-A3B-Strata)

## TTS · Wann ist die Antwort hörbar?

Sopro läuft auf der CPU und kann streamen. OmniVoice läuft auf der GPU und liefert eine Datei. Beide bekommen denselben Text und dieselbe Referenzstimme.

1. Einen kurzen gemeinsamen Text eingeben. Beide Worker separat starten, ohne den Text dazwischen zu ändern.
2. Ersten Block, Synthesezeit und RTF lesen. Die vorbereitete Aufnahme zeigt optional die beiden Sopro-Modi im selben Setup.
3. Beide WAVs anhören. Zahlen und Kürzel prüfen; die Messwerte allein zeigen keine Qualität.

Die Live-Tabelle nutzt Worker-Messwerte für ersten Block, Synthesezeit und RTF. Browser-Empfang und hörbarer Wiedergabestart sind hier nicht gemessen; der Player liefert fertige WAVs. [TTS-Anleitung für die bisherige Weboberfläche](../apps/tts/README.md)

## Umsetzung

### Oberfläche

- Startseite als Werkstattübersicht: Versuchsfrage, Bezug zum Assistenten, erste Aktion, Lernergebnis und tatsächlicher Zustand („Live verfügbar“, „Aufzeichnung vom …“, „Wartet auf GPU-Lauf“). Das Datum kommt aus der Messdatei.
- Subtasks als Arbeitsblatt: Gegenstand, Begründung, Handlung und Messwert stehen zusammen. Jede Teilaufgabe hat eine primäre Aktion und einen sichtbaren Abschluss.
- Messinstrumente: ruhige Typografie, kompakte Tabellen, sparsame Vergleichsfarben, lesbare Achsen, Datentabelle, Quelle am Wert. Auf schmalen Bildschirmen Aufgabe, Aktion und Ergebnis untereinander. Fokus und Statusmeldungen sichtbar halten.
- Texte aus dem Experiment: sachlich, direkt, auch „kein Unterschied in diesem Lauf“ erlaubt. Auf der MoE-Seite hat die reale Platzierung Vorrang; Routing-Replay bleibt ein eigener Vertiefungsschritt mit Datenherkunft.

### Technik

- `backends.TriAttentionBackend` spricht den Runner unter `LAB_KV_RUNNER_URL` an (`/health`, `/run`). Feste Aufgaben-IDs, Profile `full` und `2048`; Prefix-Reuse aus; Budget, Belegung und Eviction-Verlauf getrennt.
- `backends.StrataBackend` spricht die lokale OpenAI-kompatible Strata-API an. Live nur, wenn Health, Modell-ID und Platzierung passen. Ein llama.cpp-Server mit Qwen3 wird abgewiesen.
- Gradio nutzt die bestehenden Messrouten und den Textchat unter `POST /api/moe/chat`. [Verträge und Start](../gradio_app/README.md).
- Ein gemeinsamer Live-Slot, bis zu fünf wartende Anfragen. Aufzeichnungen bleiben jederzeit zugänglich.
- Messpakete unter `runs/` mit `manifest.json`, `results.json`, optional `series.json`, `logs.txt`. Manifest: Zeitpunkt, Hardware/GPU, Treiber/Build, Modellrevision/Quantisierung, Sampling, Kontext, Ein-/Ausgabelänge, Parallelität, Modus, Einheiten, Quelle, Status. Live, Aufzeichnung und Paper visuell trennen.
- Vorschau-Fixtures liegen unter `fixtures/`, sind `kind: "preview"` und niemals referenzfähig. Testdaten nur für UI und Tests.
- Keine festen Zeitangaben in den Stations-UI; die Zeitplanung bleibt in dieser Facilitator-Doku.

## Abnahme

- Pro Station: Eine Person erklärt ohne Einweisung, was verglichen wird, führt die erste Aktion aus und findet den Messwert.
- KV mit langer Aufgabe auf verifiziertem Backend; echte Evictions im 2.048-Profil; die kurze Kontrolle bleibt als optionale Gegenprobe; Aufzeichnung bleibt bei deaktiviertem Backend bedienbar.
- Strata auf genau einer 3090; GPU-only als Erfolg, OOM oder Inkompatibilität dokumentiert; jeder Wert ist auf Lauf/Quelle zurückführbar.
- TTS mit zwei echten Browsern, Streaming, Batch und Kopfhörern; fünf Clients separat; GPU-Wechsel und Offline-Betrieb geprobt.
- Ohne bestätigten Hardwarelauf bleibt die Station „Aufzeichnung“. API-Mock belegt die App-Integration, nicht die Workshop-Messwerte.
