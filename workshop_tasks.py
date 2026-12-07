"""Fixed workshop tasks. Replace prompts only together with a new reference run."""

KV_VARIANTS = (
    {
        "id": "full",
        "label": "Full Attention",
        "method": "fullkv",
        "budget_tokens": None,
        "color": "green",
        "description": "Kein KV-Budget; der Cache wächst mit Prompt und Ausgabe.",
    },
    {
        "id": "2048",
        "label": "TriAttention · 2.048",
        "method": "triattention",
        "budget_tokens": 2048,
        "color": "gold",
        "description": "TriAttention hält höchstens 2.048 KV-Einträge und verwirft bei Bedarf die unwichtigeren.",
    },
)

KV_TASKS = (
    {
        "id": "aime25-01",
        "label": "AIME25 · kurze Kontrolle",
        "dataset": "MathArena/aime_2025",
        "split": "train",
        "problem_id": 1,
        "kind": "control",
        "prompt": (
            "Löse die folgende AIME-Aufgabe. Gib am Ende die ganzzahlige Antwort "
            "in der Form 'Antwort: <Zahl>' aus.\n\n"
            "Find the sum of all integer bases $b>9$ for which $17_b$ is a divisor of $97_b$."
        ),
        "reference_answer": "70",
        "max_output_tokens": 1024,
        "evaluation": "exact_integer",
        "note": "Kurze Kontrolle: 1.024 Ausgabetokens; bleibt unter dem 2.048-Budget.",
    },
    {
        "id": "aime25-11",
        "label": "AIME25 · lange Generierung",
        "dataset": "MathArena/aime_2025",
        "split": "train",
        "problem_id": 11,
        "kind": "long",
        "prompt": (
            "Löse die folgende AIME-Aufgabe. Gib am Ende die ganzzahlige Antwort "
            "in der Form 'Antwort: <Zahl>' aus.\n\n"
            "A piecewise linear function is defined by\n"
            "\\[f(x) = \\begin{cases} x & \\text{if } x \\in [-1, 1) \\\\ "
            "2 - x & \\text{if } x \\in [1, 3)\\end{cases}\\]\n"
            "and $f(x + 4) = f(x)$ for all real numbers $x.$ The graph of $f(x)$ "
            "has the sawtooth pattern described by the definition.\n\n"
            "The parabola $x = 34y^2$ intersects the graph of $f(x)$ at finitely "
            "many points. The sum of the $y$-coordinates of these intersection "
            "points can be expressed in the form $\\tfrac{a + b\\sqrt c}d,$ where "
            "$a, b, c$ and $d$ are positive integers, $a, b,$ and $d$ have greatest "
            "common divisor equal to $1,$ and $c$ is not divisible by the square of "
            "any prime. Find $a + b + c + d.$"
        ),
        "reference_answer": "259",
        "max_output_tokens": 8192,
        "evaluation": "exact_integer",
        "note": "Lange Aufgabe: mindestens ein Budget muss während des Decodes greifen.",
    },
)

MOE_TASK = {
    "id": "assistant-brief",
    "label": "Assistenzlauf · Leitstelle",
    "prompt": (
        "Du bist der lokale Assistent der Leitstelle. Ein Kollege meldet: "
        "'Sensor B zeigt 23,7 Grad, die CPU-Auslastung liegt bei 64 Prozent, "
        "im Schichtjournal steht kein Eintrag.' Beschreibe in fünf Schritten, "
        "wie du die Meldung prüfst, welche Stelle du kontaktierst und was du "
        "dokumentierst. Antworte auf Deutsch und beginne direkt mit Schritt 1."
    ),
    "reference": (
        "Bewertungsregel: fünf nachvollziehbare Schritte; Sensorwert und CPU-Last "
        "aufnehmen; Schichtjournal und Bereitschaft prüfen; Prüfziffer 4060 nennen; "
        "Zeit, Rolle, Beobachtung und Ergebnis dokumentieren."
    ),
    "max_output_tokens": 1024,
    "evaluation": "qualitative",
}

MOE_STUDY_TASK = {
    "id": "study-notes",
    "label": "Lernzettel aus eigenen Notizen",
    "prompt": (
        "Ich lerne für eine Statistik-Klausur. Meine Notizen: Der Median teilt die "
        "sortierten Werte in zwei Hälften. Der Mittelwert kann durch einzelne große "
        "Werte stark steigen. Beispiel aus meiner WG: Die Monatsmieten liegen bei "
        "380, 400, 420, 450 und 950 Euro. Erstelle daraus einen kompakten Lernzettel "
        "mit Definitionen, beiden berechneten Werten und einer kurzen Übungsfrage."
    ),
    "reference": "Median: 420 Euro; Mittelwert: 520 Euro; der hohe Wert zieht den Mittelwert nach oben.",
    "max_output_tokens": 1024,
    "evaluation": "qualitative",
}


def task_by_id(station, task_id):
    tasks = KV_TASKS if station == "kv" else (MOE_TASK, MOE_STUDY_TASK)
    return next((task for task in tasks if task["id"] == task_id), None)


def variant_by_id(variant_id):
    return next((variant for variant in KV_VARIANTS if variant["id"] == variant_id), None)
