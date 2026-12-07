"""Local, deterministic feedback for the workshop questions.

These are didactic rules, not model evaluations. Every statement points
back to data that the UI actually loaded.
"""

from __future__ import annotations

from modules.presentation import kv_result_set, number, strata_placements, strata_rows


def kv_prediction(task: str, prediction: str, run: dict | None = None) -> str:
    variants, results, series = kv_result_set(run, task)
    optimized = next(
        (variant for variant in variants if variant.get("method") == "triattention"),
        None,
    )
    result = results.get(optimized.get("id"), {}) if optimized else {}
    events = result.get("events") or []
    first = (series.get(optimized.get("id"), {}).get("evictions") or []) if optimized else []
    first_token = min(first) if first else (events[0].get("token") if events else None)
    if prediction == "short":
        if result:
            if events:
                return (
                    f"Deine Vorhersage war die kurze Kontrolle. Beobachtung: "
                    f"TriAttention meldet {len(events)} Evictions"
                    + (f" ab Token {number(first_token)}." if first_token is not None else ".")
                    + " Damit greift das Budget bereits in der kurzen Aufgabe."
                )
            return (
                "Deine Vorhersage war die kurze Kontrolle. Beobachtung: In der "
                "geladenen kurzen Aufgabe bleibt TriAttention unter dem Budget; "
                "es gibt keine Eviction. Das ist ein Kontrolllauf, kein Gegenbeweis."
            )
        return (
            "Du erwartest Evictions in der kurzen Kontrolle. Prüfe nach dem Laden, "
            "ob TriAttention dort überhaupt das Budget erreicht. Ohne Eviction ist "
            "das ein Kontrolllauf, kein Gegenbeweis gegen das Verfahren."
        )
    if result:
        if events:
            return (
                f"Deine Vorhersage war die lange Aufgabe. Beobachtung: "
                f"TriAttention meldet {len(events)} Evictions"
                + (f", die erste ab Token {number(first_token)}." if first_token is not None else ".")
                + " Full Attention wächst ohne diese Begrenzung weiter."
            )
        return (
            "Du erwartest Evictions in der langen Aufgabe. Beobachtung: In diesem "
            "Lauf bleibt der Cache unter dem Budget; es gibt keine Eviction. "
            "Für die Wirkung des Budgets braucht es einen längeren Lauf."
        )
    return (
        "Du erwartest Evictions in der langen Aufgabe. Achte auf den ersten "
        "Eviction-Punkt und darauf, ob die Antwort am Ausgabelimit endet. "
        "Das Budget ist die Obergrenze, nicht die tatsächlich gehaltene Belegung."
    )


def kv_apply(choice: str, run: dict | None, task_id: str) -> str:
    variants, results, series = kv_result_set(run, task_id)
    optimized = next(
        (variant for variant in variants if variant.get("method") == "triattention"),
        None,
    )
    result = results.get(optimized.get("id"), {}) if optimized else {}
    events = result.get("events") or []
    first = (series.get(optimized.get("id"), {}).get("evictions") or []) if optimized else []
    first_token = min(first) if first else (events[0].get("token") if events else None)
    if choice == "2048":
        return (
            "Beobachtung: TriAttention hält grob das Budget"
            + (f" und greift ab Token {number(first_token)} ein." if first_token is not None else ".")
            + " Die Endantwort ist in dieser Messung "
            + ("abgeschnitten" if result.get("status") == "truncated" else "nicht abgeschnitten")
            + ". Für eine längere Analyse würde ich zuerst genau diese Aufgabe mit "
            "größerem Ausgabelimit wiederholen."
        )
    if choice == "full":
        return (
            "Full Attention vermeidet die Eviction, wächst aber weiter. Prüfe als "
            "nächsten Test dieselbe lange Aufgabe mit größerem Ausgabelimit und "
            "vergleiche Speicherbelegung sowie Antwortstatus."
        )
    if choice == "3072":
        return (
            "3.072 ist ein sinnvoller nächster lokaler Test, weil es zwischen "
            "Full Attention und 2.048 liegt. Für dieses Messpaket liegt kein "
            "3.072-Lauf vor; der Paper-Wert 40,8 % ist keine lokale Antwortquote."
        )
    return (
        "Ohne eine vollständige Antwort ist die Entscheidung offen. Wiederhole "
        "die lange Aufgabe mit größerem Ausgabelimit, bevor du das Budget "
        "für eine Analyse festlegst."
    )


def strata_prediction(prediction: str, run: dict | None = None, task_id: str = "assistant-brief") -> str:
    rows = strata_placements(run, task_id)
    gpu_only = next((row for row in rows if row.get("placement_id") == "gpu-only"), None)
    if prediction == "yes":
        if gpu_only:
            return (
                "Deine Vorhersage war: GPU-only reicht. Beobachtung: Die "
                f"GPU-only-Referenz steht auf „{gpu_only.get('status')}“; "
                "prüfe jetzt, ob dieselbe GGUF und derselbe Kontext verwendet wurden."
            )
        return (
            "Du hältst GPU-only für ausreichend. Prüfe, ob die aufgezeichnete "
            "GPU-only-Referenz wirklich mit derselben GGUF und demselben Kontext "
            "gestartet ist. Dateigröße allein belegt keinen GPU-Platz."
        )
    if prediction == "offload":
        if rows:
            return (
                "Du erwartest Auslagerung. Beobachtung: In der geladenen Tabelle "
                "stehen GPU- und Host-Werte getrennt; ein OOM oder Formatfehler "
                "wird als eigener Status geführt."
            )
        return (
            "Du erwartest Auslagerung. Prüfe getrennt GPU-VRAM, Host-RAM und "
            "den aktiven Parameteranteil; ein OOM oder ein Formatfehler ist "
            "keine Durchsatzmessung."
        )
    if rows:
        if gpu_only:
            return (
                "Du willst zuerst die Speicherplatzierung sehen. Beobachtung: "
                "Die geladene Messung enthält eine GPU-only-Referenz und eine "
                "Strata-Zeile mit getrennten GPU-/Host-Werten."
            )
        return (
            "Du willst zuerst die Speicherplatzierung sehen. Beobachtung: "
            "Die geladene Messung nennt GPU- und Host-Werte getrennt; "
            "belastbar wird die Aussage erst mit einer passenden GPU-only-Referenz."
        )
    return (
        "Du willst zuerst die Speicherplatzierung sehen. Das ist belastbar: "
        "Ohne getrennte GPU-/Host-Werte und eine GPU-only-Referenz bleibt "
        "die Aussage auf „hat geantwortet“ beschränkt."
    )


def strata_apply(choice: str, run: dict | None, task_id: str) -> str:
    rows = strata_rows(run, task_id)
    if choice == "context":
        return (
            "Richtig: Wiederhole mit größerem Kontext und lies erneut Startstatus, "
            "Zeit bis zum ersten Token und gemeldeten VRAM/Host-RAM. Nur so "
            "siehst du den Preis der Auslagerung."
        )
    if choice == "gpu_only":
        return (
            "Sinnvoll, wenn du die GPU-only-Referenz zuerst sauber belegen willst. "
            "Achte auf dieselbe GGUF, denselben Prompt und dass der Prozess nicht "
            "stillschweigend auf CPU ausweicht."
        )
    if not rows:
        return "Es ist noch keine Messung geladen; die Entscheidung bleibt offen."
    return (
        "Die vorhandenen Zeilen sind eine Messung, keine Prognose. Für eine "
        "belastbare Planung fehlen zwei erfolgreiche, vergleichbare Läufe und "
        "die getrennte Speicherplatzierung."
    )


def tts_prediction(prediction: str, results: dict[str, dict] | None = None) -> str:
    if results:
        first = {
            name: result.get("first_audio_ms")
            for name, result in results.items()
            if result and isinstance(result.get("first_audio_ms"), (int, float))
        }
        if len(first) >= 2:
            lead = min(first, key=first.get)
            return (
                f"Deine Vorhersage war {prediction}. Beobachtung: {lead.capitalize()} "
                "meldet den ersten Audioblock früher. Prüfe zusätzlich die "
                "vollständige Synthese; der erste Block ist nicht das Ende."
            )
        if first:
            name = next(iter(first))
            return (
                f"Deine Vorhersage war {prediction}. Beobachtung: Nur "
                f"{name.capitalize()} hat einen ersten Block gemeldet; ein "
                "direkter Vergleich fehlt."
            )
    if prediction == "sopro":
        return (
            "Du erwartest Sopro zuerst. Prüfe nicht nur den ersten Block, sondern "
            "auch, ob die Engine am Ende fertig ist. Erster Block und vollständige "
            "Synthese sind zwei verschiedene Wartezeiten."
        )
    if prediction == "omni":
        return (
            "Du erwartest OmniVoice zuerst. Das wäre ein anderer Pfad als beim "
            "Streaming: Entscheidend ist, wann der erste Block beim Adapter "
            "ankommt und wann die vollständige Datei vorliegt."
        )
    return (
        "Du erwartest keinen klaren Unterschied. Trenne trotzdem erste Ausgabe, "
        "Synthesezeit und RTF; sie können in unterschiedliche Richtungen zeigen."
    )


def tts_apply(choice: str) -> str:
    if choice == "stream":
        return (
            "Für einen wartenden Menschen ist der frühe erste Block das relevante "
            "Signal. Prüfe zusätzlich, wie lange die vollständige Ausgabe braucht."
        )
    if choice == "batch":
        return (
            "Für eine vorproduzierte Datei zählt die vollständige Synthese und "
            "ein robuster Dateipfad. Prüfe RTF und Audioqualität, nicht nur den "
            "ersten Block."
        )
    return (
        "Beide Wege sind gerechtfertigt, wenn du die Wartezeit nennst, die für "
        "deinen Fall zählt. Ohne diese Angabe ist die Entscheidung nicht begründet."
    )
