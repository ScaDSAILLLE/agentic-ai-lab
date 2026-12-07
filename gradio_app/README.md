# Agentic AI Performance Lab · Gradio

Dünne, portable Gradio-Oberfläche für die drei getesteten Stationen. Die
Gradio-App startet **keine Modelle, Worker oder den Gateway**. Sie liest den
vorhandenen Gateway unter `LAB_GATEWAY_URL` und verwendet ausschließlich die
dokumentierten Aufgaben- und Profil-IDs.

## Start

```bash
cd gradio_app
uv sync
uv run app.py
```

Lokal: <http://127.0.0.1:7860>.

Für einen Workshop-Link:

```bash
uv run app.py --share
```

Der Share-Link wird von Gradio erzeugt. Gateway, Runner und Worker bleiben
lokal. Optionaler Zugangsschutz:

```bash
LAB_GRADIO_AUTH='workshop:geheim' uv run app.py --share
```

Weitere Schalter und Standardwerte stehen in `.env.example`. Die geprüfte
Gradio-Version ist **6.22.0** (siehe `uv.lock`).

## Bedienlogik

Jede Station hat:

- eine Vorhersage,
- eine vorbereitete Messung zum Laden,
- einen Live-Lauf,
- **Stoppen** für den aktuellen Gradio-Lauf,
- Ergebnis, Auswertung und eine Transferfrage.

Die Live-Läufe laufen über eine Gradio-Warteschlange mit einem Ausführungsplatz.
Ein zweiter Live-Lauf wartet, bis der erste beendet ist. Vorbereitete
Aufzeichnungen und Worker-Status lassen sich auch während eines laufenden Jobs
laden. Das ist die didaktische Rechenfenster-Regel für die zwei GPUs.

**Stoppen** trennt den aktuellen Gradio-Messstrom. Der Gateway- oder Worker-Lauf
kann bis zum nächsten Messpunkt im Hintergrund weiterlaufen; deshalb bleibt die
Warteschlange auf einen Live-Platz begrenzt. Ein harter Abbruch auf GPU-Ebene
ist noch nicht Teil dieser ersten Fassung.

## Anbindung

| UI | Gateway-Route | Feste Eingabe |
|---|---|---|
| TriAttention | `GET /api/kv/data?task_id=...` | `aime25-01`, `aime25-11` |
| TriAttention live | `POST /api/kv` | `{task_id}` |
| Strata | `GET /api/moe/data` | `assistant-brief` |
| Strata live | `POST /api/moe` | `{task_id}` |
| Sprachausgabe | `GET /api/status` | feste Presets |
| Sprachausgabe live | `POST /api/tts/{sopro,omnivoice}` | Text max. 500 Zeichen |

Die `task_id`-Abfrage bei `/api/kv/data` ist eine additive Erweiterung des
getesteten Gateways. Ohne Abfrage bleibt die bisherige Route unverändert und
liefert die neueste Messung.

## Datenstand dieser Workstation

- TriAttention: reale Aufzeichnungen für die lange Aufgabe (Full Attention und
  2.048, 50 Evictions) und die kurze Kontrolle (Full Attention und 2.048, keine
  Eviction). Beide sind wegen des Ausgabelimits als abgeschnitten markiert.
- 3.072 ist lokal nicht gemessen. Die 40,8 % / 2,5× sind ausschließlich
  Paper-Werte und stehen in der Paper-Übung.
- Strata: A/B-Aufzeichnung mit GPU-only-Referenz und Strata-Platzierung.
- Sprachausgabe: Sopro ist auf der CPU verfügbar, OmniVoice auf GPU 0 ist für
  den TriAttention-Block pausiert. Die UI zeigt den ausgefallenen Worker als
  Fehlerzeile; Sopro bleibt einzeln bedienbar.

## Sprachausgabe

Die erste Fassung gibt fertige WAV-Dateien aus und kennzeichnet das ausdrücklich.
Der erste Block wird am Worker gemessen, nicht am Browser. Browser-Empfang und
hörbarer Wiedergabestart sind nicht live gemessen; Gradio puffert den Transport.
Ein späterer Streaming-Ausbau kann den Worker-PCM-Strom direkt an
`gr.Audio(streaming=True)` anbinden.

## Tests

```bash
cd gradio_app
uv sync --extra dev
uv run pytest
```

Geprüft: Gradio 6.22.0, Formatter, Tabellen-/Plot-Aufbau, Worker-Fehlerzeilen,
lokaler Start, Share-Link-Erzeugung und die echten Gateway-Aufrufe für die
vorhandenen Daten. Ein zweites physisches Gerät für den Share-Link muss vor dem
Workshop separat geprüft werden.

## Alte Oberfläche

Der bisherige Lab-Server unter <http://127.0.0.1:8000/> bleibt unverändert
nutzbar. Die Gradio-App ist eine zusätzliche Oberfläche, kein Ersatz für die
bestehenden Startskripte.
