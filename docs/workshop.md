# Moderation und Messprotokoll

## Performance Deep Dive · 17:15–17:45 Uhr

| Minuten | Ablauf | Ergebnis |
|---|---|---|
| 0–4 | Matthias' System einordnen. Eine konkrete Agenten-Aufgabe zeigen, Vorhersage zum Prefix und zum Expert-Cache abfragen. | Alle Gruppen kennen die beiden Entscheidungen. |
| 4–12 | KV-Paar messen. Die Request-ID verschieben und das Paar wiederholen. | Jede Gruppe kann die Veränderung vor dem ersten Text an wiederverwendeten Tokens erklären. |
| 12–20 | MoE-Station. Unter einem VRAM-Budget eine Konfiguration auswählen, Aufgabe wechseln und die Wahl überprüfen. | Jede Gruppe nennt eine Speicher-/Latenz-Abwägung und eine Grenze des Replays. |
| 20–27 | Zwei Gruppen vergleichen ihre Ergebnisse. An Matthias' Promptstruktur und echte Strata-Modellunterstützung anknüpfen. | Entscheidungen lassen sich auf das vorgestellte System übertragen. |
| 27–30 | Puffer und Überleitung zur offenen Diskussion. | Offene Fragen sammeln. |

TTS eignet sich für den Voice-Block um 16:15 Uhr oder für die offene Diskussion. Gebt für ein TTS-Experiment etwa sechs Minuten. In Zweiergruppen geht eine Person an Tastatur und Kopfhörer, die andere liest Timings und Ressourcenwerte.

## Versuchskarten

### KV · verspätete Request-ID

1. Schätzt für ein Handbuch mit 8.192 Tokens den wiederverwendbaren Anteil.
2. Sucht im A/B-Paar den Unterschied bei erstem Text, Prefill und Decode.
3. Bewegt die Request-ID nach vorn. Sagt voraus, wie sich der farbige Balken und die Zahl der Cache-Tokens ändern. Wiederholt die Messung mit gleicher Länge.
4. Übertragt das Ergebnis auf einen Prompt mit Agentenrolle, statischer Werkzeugbeschreibung und pro Request wechselnden Metadaten.

### MoE · Speicherbudget

1. Wählt „Betriebsanleitung“ und 4 GiB für den Expert-Cache. Vergleicht LRU und das vorgeladene Profil.
2. Wechselt zu „Code“. Erklärt den Unterschied anhand des geänderten Zugriffsprofils.
3. Wählt für eure 3090 aus den aufgezeichneten A/B/C-Läufen eine Platzierung unter einem VRAM-Limit. Vergleicht mit der aktuellen Live-Konfiguration.
4. Nennt eine Strata-Funktion, die im echten System über das Replay hinausgeht, etwa einen adaptiven Expertentausch oder die Wahl des RAM-/Dateipfads.

### TTS · erster Ton

1. Startet die längere Durchsage mit Sopro-Streaming und OmniVoice gleichzeitig. Wählt eine Engine für direkte Wiedergabe.
2. Startet den gleichen Text mit dem Sopro-Dateimodus. Schaut auf den ersten Block im Browser, Gesamtsynthese und Real-Time Factor.
3. Hört beide WAV-Ausgaben nacheinander an. Vergleicht die Verständlichkeit der Zahlen und Abkürzungen.
4. Entscheidet, für welchen Anwendungsfall die geringere Startwartezeit relevant ist und für welchen die vollständige Ausgabe reicht.

## Messregeln

- Ein Versuchsblock verwendet denselben Host, dieselbe Engine-Version, Modellrevision und Quantisierung. Schreibt Kontext, Threads, GPU und relevante Flags auf. A/B-Reihenfolge bei der Probe wechseln, soweit der Versuchsaufbau es zulässt.
- KV misst Serveranfrage bis zum ersten sichtbaren Text und getrennt Prefill und Decode. Vor jedem Teilversuch wird der Slot geleert. Der Warm-Run wird mit einer anderen Frage im selben Slot vorbereitet. Die Prime-Anfrage liegt außerhalb der Messzeit.
- MoE verwendet dieselbe Karte für A/B/C. Interpretiert B und C als kontrollierten Cache-Vergleich. Haltet Layer-Offload, Sampling, Cache-Miss-CPU-Anteil und kurze Ausgabelänge fest. Zeichnet nach Warm-up fünf Läufe je Aufgabe und Modus auf und betrachtet Median und Spanne. Weist Geräte-VRAM als solchen aus.
- TTS erfasst Warm-Run-Synthese und RTF im Worker. Der Browser misst den ersten empfangenen Audioblock ab Anfragestart inklusive Warteschlange und Netzwerk. Der geschätzte Wiedergabestart verwendet die geplante AudioContext-Zeit und den vom Browser gemeldeten Ausgabelatenzwert. Das ist keine Mikrofonmessung am Lautsprecher.
- Ressourcenwerte für TTS beziehen sich auf den jeweiligen Worker. 100 % CPU entsprechen etwa einem voll ausgelasteten logischen Kern. RSS enthält den gesamten Prozessspeicher, CUDA-Tensorspeicher die aktuell von PyTorch belegten Tensoren. Wollt ihr GPU-Auslastung oder den gesamten VRAM dazulegen, nutzt `nvidia-smi` am Host und beschriftet die Werte als geräteweit.
- Macht den Lasttest getrennt vom Referenzlauf. Sonst kann zum Beispiel die RAM-Last eines CPU-Offload-Jobs die TTS-Werte beeinflussen. Hebt Rohdaten auf und wählt für die Diskussion eine Messreihe, bei der Fehlversuche und Streuung erklärbar sind.

## Abnahme vor dem Meetup

- KV-Paar für kurze und lange Kontexte mit früher und später Request-ID ausführen. Backend-Felder überprüfen. Bei später ID sollte ein Großteil des Handbuchs im Warm-Run als Cache-Hit sichtbar sein.
- A/B/C auf derselben 3090 vorab aufnehmen. Ein Konfigurationswechsel startet den MoE-Server neu. Wenn A an der VRAM-Grenze scheitert, verwendet die B/C-Referenz und protokolliert A im Moderationsblatt als nicht verfügbar.
- Sopro und OmniVoice einzeln und zusammen starten. Deutsche Referenz, Transkript, Streaming, WAV-Wiedergabe und beide TTS-Karten prüfen.
- Fünf gleichzeitige Clients pro Station unter Veranstaltungslast testen. DNS-freie LAN-URL, Audio und Wartezeiten an echten Laptops prüfen. Warme Backends und Modelldateien vor Beginn bereithalten.
