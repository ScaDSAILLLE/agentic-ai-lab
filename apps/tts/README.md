# Sopro und OmniVoice parallel

Die Station hat einen gemeinsamen Text und zwei unabhängig laufende Worker. Der Button „Beide parallel starten“ schickt zwei Anfragen an den Gateway. Sopro rechnet auf CPU, OmniVoice auf CUDA. Für direkte Wiedergabe wählt ihr eine Stimme. Nach Abschluss stehen beide WAVs im Browser bereit.

## Stimme vorbereiten

Sopro benötigt für die hier gezeigte Generierung eine Referenzaufnahme. Die Projekt-Doku nennt 5–20 Sekunden. Etwa **6–10 Sekunden** deutsch eingesprochener, sauberer Ton passen auch zur Empfehlung von OmniVoice. Legt die Aufnahme unter `voice/reference.wav` ab und schreibt das gesprochene Transkript in `voice/reference.txt`. Nutzt eine Person, die dem Einsatz der Aufnahme und der erzeugten Beispiele zugestimmt hat.

Die Worker laden dieselbe Aufnahme einmal. Sopro erstellt je ein vorbereitetes Profil für Streaming und Dateiausgabe. OmniVoice erstellt seinen Voice-Clone-Prompt mit Audio und Transkript. Die Referenzen bleiben auf dem Host. Beim ersten Start sind Modelldownloads erforderlich. Pakete und Startbefehle stehen in der [Windows-Anleitung](../../docs/windows.md#3-sopro-und-omnivoice-parallel-starten).

## Was die Anzeige misst

| Anzeige | Definition |
|---|---|
| Erster Block im Browser | Zeit vom Browser-Request bis zum Empfang der ersten PCM-Daten. Enthält Warteschlange und Netzwerk. |
| Wiedergabestart | Geschätzter Start für die direkt gewählte Engine, inklusive der vom Browser gemeldeten Audioausgabelatenz. |
| Erster Block im Server | Zeit von der aktiven Worker-Ausführung bis zum ersten ausgabefähigen PCM-Block. |
| Synthese und RTF | Zeit im Worker inklusive Umwandlung und Auslieferung der Blöcke. RTF ist Synthesezeit dividiert durch erzeugte Audiodauer. |
| CPU und RAM | Prozess-CPU-Zeit, CPU-Auslastung im Verlauf und RSS. |
| CUDA-Tensoren | Vom OmniVoice-PyTorch-Allocator aktuell belegter Tensorspeicher. |

Für den kontrollierten Vergleich denselben Text zweimal starten und nur den Sopro-Ausgabemodus wechseln. Die Sopro-Pfade können sich bei Aussprache und Klang unterscheiden. Der Vergleich Sopro/OmniVoice beschreibt den gesamten Stack aus Modell, Hardware und Ausgabemodus. Der Browser kann bei HTTP im LAN Audio per Klick starten. Bei abgebrochenem Browserlauf reagiert ein Worker spätestens bei seiner nächsten Ausgabe auf die getrennte Verbindung.

Upstream: [Sopro v2 Turbo](https://github.com/samuel-vitorino/sopro), [OmniVoice](https://github.com/k2-fsa/OmniVoice) und [OmniVoice Model Card](https://huggingface.co/k2-fsa/OmniVoice). OmniVoice-Code steht unter Apache 2.0, die vortrainierten Gewichte werden laut Model Card unter CC BY-NC angeboten.
