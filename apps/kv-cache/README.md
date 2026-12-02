# Prefix-Caching

Die [Windows-Anleitung](../../docs/windows.md) startet diesen Backend-Dienst auf Port 8081. Der Browser öffnet `/kv-cache/`. Legt für einen Live-Vergleich vor dem Meetup eine Kontextlänge fest, die einen sichtbaren Prefill-Unterschied bringt und auch unter Last in die Zeit passt.

Die Station synthetisiert ein festes Handbuch und kürzt es mit dem Backend-Tokenizer auf die gewählte Länge. Der Zielprompt wird für beide Läufe als dieselbe Tokenfolge gesendet. Ein zweiter Prompt mit anderer Frage füllt zuvor den Slot des Warm-Laufs. Die eigene Request-ID pro Messpaar hält verschiedene Durchgänge auseinander. Der Server verwendet einen Slot; die Warteschlange hält jeweils das ganze Messpaar zusammen. Der RAM-Prompt-Cache und die Wiederverwendung über KV-Shifting sind im Launcher deaktiviert.

Priming, Slot-Erase und Wartezeit liegen außerhalb der angezeigten Modellmessungen. Die Prefix-Länge stammt aus dem Tokenvergleich, Cache-Treffer und Prefill aus dem Backend. Die Timeline startet mit dem Aufruf des Inferenz-Endpoints. Mit „Messdaten als JSON“ könnt ihr die zwei Layouts und mehrere Wiederholungen im eigenen Browser vergleichen.

**Erwartung zur Gegenprobe:** Steht die wechselnde ID vor dem Handbuch, endet der gemeinsame Prefix früh. Die Handbuch-Tokens müssen beim Zielrequest erneut verarbeitet werden.
