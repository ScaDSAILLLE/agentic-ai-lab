# Agentic AI Performance Lab – Workshop-Konzept

Der persönliche KI-Assistent verbindet Arbeitsschritte, Werkzeuge und Sprache. Im Lab werden drei Entscheidungen untersucht. Jede Station zeigt Mechanismus, Messung, Grenzen und eine Entscheidungsregel. Der Windows-Betrieb steht in [windows.md](windows.md); auf diesem Rechner läuft Strata im WSL2-Linux-Pfad nach [setup-strata-wsl.md](setup-strata-wsl.md).

## Ablauf

Der Performanceblock ist auf 30 Minuten ausgelegt. Eine Person bedient den Versuch, eine zweite liest Messwerte und formuliert die Entscheidung.

| Zeit | Aufgabe | Ergebnis |
|---|---|---|
| 0–10 min | Lernchat: Full Attention mit TriAttention vergleichen; die kurze Kontrolle zum Gegencheck öffnen. | Eine beobachtete Eviction finden und einen Qualitätstest für längere Chats planen. |
| 10–20 min | Lernzettel auf der 3090: GPU-only und Strata anhand des Startversuchs vergleichen. | Startstatus einordnen und den nächsten Test mit mehr Kontext nennen. |
| 20–30 min | Bahnhof: dieselbe Sopro-Ansage als Datei und in Blöcken vergleichen; Zahlen/Kürzel probehören. | Ersten Block und Syntheseende unterscheiden, je eine Messgröße für Gespräch und Clip wählen. |

Je Station: **2 Min. Vorhersage, 4 Min. Messung lesen, 3 Min. übertragen, 1 Min. Kernaussage**. Keine Gruppe muss auf eine freie GPU warten: KV und Strata aus den Aufzeichnungen starten und die feste Bahnhofsdurchsage vorab aufnehmen. Hardware-Zeitfenster für Live-Vertiefung siehe [Gradio-Betrieb](gradio-app.md).

## KV-Cache · Welche Teile der Generierung bleiben verfügbar?

Qwen3-8B generiert Token für Token. Der KV-Cache wächst mit. Full Attention behält jeden Eintrag; TriAttention bewertet Keys nach ihrer erwarteten Wichtigkeit und hält den Cache bei 2.048 Einträgen. Prefix-Reuse ist für diesen Versuch ausgeschaltet.

| Teilaufgabe | Handlung | Messwert |
|---|---|---|
| Budget vorhersagen | Kurze Kontrolle und lange Aufgabe wählen; erste Eviction schätzen. | Prompt-/Ausgabelänge, Budget, erste Eviction. |
| Zwei Läufe vergleichen | Full Attention und TriAttention (2.048) übereinanderlegen; Eviction-Verlauf und Endantwort prüfen. | KV-Belegung, Decode-Tokens/s, Evictions, Richtigkeit, Abbruch. |
| Budget begründen | Entscheiden, ob 2.048 Einträge für den Assistenzlauf reichen. | Ein Lauf ist kein Trefferquoten-Nachweis; dafür mehrere Aufgaben nötig. |

Darstellung: Full Attention als ungebremste Referenz, TriAttention als zweite Kurve; X-Achse generierte Tokens, Y-Achse gehaltene KV-Einträge; Budget, Eviction-Punkte und die gesparte Fläche markiert. Der Eviction-Verlauf listet Vorher, Nachher und Entfernt je Eingriff. Fehlende Telemetrie bleibt leer und wird als „vom Backend nicht geliefert“ beschriftet. Vorreservierter VRAM ist keine Cache-Belegung.

Paper: Bei 3.072 KV-Tokens 40,8 % auf AIME25 und 2,5× Durchsatz bei gleicher Trefferquote; bei 2.048 Tokens 32,9 %. Paper-Werte und lokale Decode-Raten werden getrennt beschriftet. [Projektseite](https://weianmao.github.io/tri-attention-project-page/) · [Paper](https://arxiv.org/abs/2604.04921) · [Implementierung](https://github.com/WeianMao/triattention)

## MoE · Was passt auf eine RTX 3090?

Qwen4-35B-A3B aktiviert pro Token nur einen Teil der Parameter. Die Laufzeit muss die benötigten Experten trotzdem verfügbar machen. Strata kann Gewichte zwischen GPU und Host platzieren.

| Teilaufgabe | Handlung | Messwert |
|---|---|---|
| Speicherbedarf | Dasselbe GGUF-Profil prüfen, das in beiden Engines läuft. | Gewichte, PLE-Tabelle, Kontext-/Laufzeitbedarf. Dateigröße ist keine GPU-Belegung. |
| Startversuch | Aufgezeichnete GPU-only-Probe öffnen, vorbereiteten Strata-Lauf starten. | Startstatus, GPU-VRAM, Host-RAM, Platzierung, Fehlerphase. |
| Betrieb abwägen | Nur bei zwei erfolgreichen Läufen Start und Decode vergleichen. | Auslagerung schafft Platz; die Latenzkosten stehen in der Messung. |

A und B verwenden dieselbe Unsloth-UD-Q4_K_XL-GGUF; C ist die optionale Balanced-Demo mit eigener Quantisierung. Tabelle: exakt eine Zeile pro getesteter Kombination aus Backend, Modell und Platzierung. GPU- und Host-Werte mit Quelle und Zeitfenster. OOM, inkompatibler Loader oder fehlender Vergleichslauf: Durchsatz und Faktor bleiben leer. Balanced/Ultra sind eigene Pakete mit eigener Quantisierung. Der Live-Lauf nutzt eine vorbereitete Strata-Konfiguration; die GPU-only-Probe und A/B kommen aus echten Aufzeichnungen. [Strata 0.2.26](https://github.com/Niko1221/Strata/releases/tag/v0.2.26) · [Qwen4-Pakete](https://huggingface.co/strata-engine/Qwen4-35B-A3B-Strata)

## TTS · Wann ist die Antwort hörbar?

Sopro läuft auf der CPU und kann streamen. OmniVoice läuft auf der GPU und liefert eine Datei. Beide bekommen denselben Text und dieselbe Referenzstimme.

1. Vorhersagen, ob Streaming beim ersten Block und bei der fertigen Synthese führt.
2. Sopro in beiden Modi mit derselben Bahnhofsdurchsage messen. OmniVoice ist ein Zusatzvergleich, wenn der Worker verfügbar ist.
3. Fertige WAV-Dateien anhören; „18:25 Uhr“ und „S3“ prüfen. Für eine wartende Person und einen fertigen Clip eine passende Messgröße wählen.

Gradio misst den ersten Block am Worker und separat am Adapter. Browser-Empfang und hörbarer Wiedergabestart sind hier nicht gemessen. Synthesezeit und RTF kommen vom Worker; der Player liefert fertige WAVs. [TTS-Anleitung für die bisherige Weboberfläche](../apps/tts/README.md)

## Umsetzung

### Oberfläche

- Startseite als Werkstattübersicht: Versuchsfrage, Bezug zum Assistenten, erste Aktion, Lernergebnis und tatsächlicher Zustand („Live verfügbar“, „Aufzeichnung vom …“, „Wartet auf GPU-Lauf“). Das Datum kommt aus der Messdatei.
- Subtasks als Arbeitsblatt: Gegenstand, Begründung, Handlung und Messwert stehen zusammen. Jede Teilaufgabe hat eine primäre Aktion und einen sichtbaren Abschluss.
- Messinstrumente: ruhige Typografie, kompakte Tabellen, sparsame Vergleichsfarben, lesbare Achsen, Datentabelle, Quelle am Wert. Auf schmalen Bildschirmen Aufgabe, Aktion und Ergebnis untereinander. Fokus und Statusmeldungen sichtbar halten.
- Texte aus dem Experiment: sachlich, direkt, auch „kein Unterschied in diesem Lauf“ erlaubt. Auf der MoE-Seite hat die reale Platzierung Vorrang; Routing-Replay bleibt ein eigener Vertiefungsschritt mit Datenherkunft.

### Technik

- `backends.TriAttentionBackend` spricht den Runner unter `LAB_KV_RUNNER_URL` an (`/health`, `/run`). Feste Aufgaben-IDs, Profile `full` und `2048`; Prefix-Reuse aus; Budget, Belegung und Eviction-Verlauf getrennt.
- `backends.StrataBackend` spricht die lokale OpenAI-kompatible Strata-API an. Live nur, wenn Health, Modell-ID und Platzierung passen. Ein llama.cpp-Server mit Qwen3 wird abgewiesen.
- `server.py` bietet `/api/status`, `/api/kv/data`, `/api/moe/data`, `POST /api/kv` mit `{task_id}` und `POST /api/moe` mit `{task_id}`. TTS-Routen bleiben.
- Pro Station ein aktiver Lauf, begrenzte Warteschlange, sichtbare Position, Timeout und Fehler. Belegte Station: Aufzeichnung direkt öffnen. Browser sendet nur Aufgaben-/Profil-IDs.
- Messpakete unter `runs/` mit `manifest.json`, `results.json`, optional `series.json`, `logs.txt`. Manifest: Zeitpunkt, Hardware/GPU, Treiber/Build, Modellrevision/Quantisierung, Sampling, Kontext, Ein-/Ausgabelänge, Parallelität, Modus, Einheiten, Quelle, Status. Live, Aufzeichnung und Paper visuell trennen.
- Vorschau-Fixtures liegen unter `fixtures/`, sind `kind: "preview"` und niemals referenzfähig. Testdaten nur für UI und Tests.
- Keine festen Zeitangaben in den Stations-UI; die Zeitplanung bleibt in dieser Facilitator-Doku.

## Abnahme

- Pro Station: Eine Person erklärt ohne Einweisung, was verglichen wird, führt die erste Aktion aus und findet den Messwert.
- KV mit langer Aufgabe auf verifiziertem Backend; echte Evictions im 2.048-Profil; die kurze Kontrolle bleibt als optionale Gegenprobe; Aufzeichnung bleibt bei deaktiviertem Backend bedienbar.
- Strata auf genau einer 3090; GPU-only als Erfolg, OOM oder Inkompatibilität dokumentiert; jeder Wert ist auf Lauf/Quelle zurückführbar.
- TTS mit zwei echten Browsern, Streaming, Batch und Kopfhörern; fünf Clients separat; GPU-Wechsel und Offline-Betrieb geprobt.
- Ohne bestätigten Hardwarelauf bleibt die Station „Aufzeichnung“. API-Mock belegt die App-Integration, nicht die Workshop-Messwerte.
