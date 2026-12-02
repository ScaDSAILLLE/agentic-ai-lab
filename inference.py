"""Measurements against a single-slot llama-server instance."""

import json
import time
import urllib.request
from functools import lru_cache

from runtime import LabError, clock, get_json, ms, request

MOE_PROMPTS = {
    "betrieb": "Beschreibe in vollständigen deutschen Sätzen, wie du die Ursache für ein langsames lokales Assistenzsystem eingrenzen würdest. Beginne direkt mit der Antwort.\nAntwort:",
    "code": "Write only the body of a Python function that merges two sorted iterators without materializing either one. Include short comments and a usage example.\n\ndef merge_sorted(left, right):\n",
}

PASSAGES = (
    "Die Leitstelle hält ein tägliches Schichtprotokoll. Die Frühschicht prüft den Registereintrag, "
    "liest die letzten drei Ereignisse und dokumentiert offene Rückfragen im gemeinsamen Journal.",
    "Für den Wechsel in den Ersatzbetrieb prüft die Bereitschaft zuerst die Messwerte der Nordhalle. "
    "Die Entscheidung und der Zeitpunkt kommen in das Protokoll, das die Folgeschicht erhält.",
    "Bei widersprüchlichen Angaben fragt der Assistent die zuständige Schichtleitung. "
    "Eine bestätigte Anweisung enthält den Zeitpunkt, die verantwortliche Rolle und die nächste Prüfung.",
    "Die Funkgeräte liegen im Materialraum. Defekte Geräte kommen in das obere Fach; geladene "
    "Ersatzgeräte werden nach der Inventarnummer sortiert und bei der Übergabe durchgezählt.",
    "Die Zentrale dokumentiert Abweichungen im Journal. Für jede Abweichung werden Ort, Beobachtung, "
    "verwendetes Messgerät und die bereits geprüften Erklärungen festgehalten.",
)


def tokenize(base, prompt):
    data = get_json(base + "/tokenize", {"content": prompt, "add_special": False})
    return data["tokens"]


@lru_cache(maxsize=6)
def manual(base, length):
    text = "\n".join(f"Abschnitt {i:04d}. {PASSAGES[i % len(PASSAGES)]}" for i in range(650))
    tokens = tokenize(base, "\nHandbuch der Leitstelle\n" + text)
    if len(tokens) < length:
        raise LabError("Das Handbuch ist für diesen Tokenizer zu kurz.")
    return tuple(tokens[:length])


def completion(base, prompt, *, reuse, count, emit):
    payload = {
        "prompt": prompt,
        "stream": True,
        "cache_prompt": reuse,
        "n_cache_reuse": 0,
        "id_slot": 0,
        "n_predict": count,
        "ignore_eos": True,
        "temperature": 0,
        "seed": 42,
    }
    start = clock()
    first = None
    content = []
    summary = None
    with request(base + "/completion", payload, timeout=150) as response:
        for line in response:
            if not line.startswith(b"data:"):
                continue
            data = line[5:].strip()
            if data == b"[DONE]":
                break
            event = json.loads(data)
            if "error" in event:
                raise LabError("llama-server meldet einen Fehler. Bitte Kontextgröße und Log prüfen.")
            piece = event.get("content", "")
            if piece:
                if first is None and piece.strip():
                    first = clock()
                    emit({"kind": "first", "ms": ms(first - start)})
                content.append(piece)
            if event.get("stop"):
                summary = event
    if summary is None:
        raise LabError("llama-server hat keine abschließenden Messdaten geliefert.")
    timings = summary.get("timings", {})
    return {
        "ttft_ms": ms(first - start) if first is not None else None,
        "total_ms": ms(clock() - start),
        "cached_tokens": timings.get("cache_n", summary.get("tokens_cached")),
        "processed_tokens": timings.get("prompt_n"),
        "prefill_ms": timings.get("prompt_ms"),
        "decode_ms": timings.get("predicted_ms"),
        "decode_tps": timings.get("predicted_per_second"),
        "generated_tokens": timings.get("predicted_n", summary.get("tokens_predicted")),
        "answer": "".join(content),
    }


def kv_pair(base, length, placement, order, emit):
    prefix = tokenize(base, "Du bist Teil der Leitstelle. Verwende das Handbuch und antworte knapp auf Deutsch.")
    document = list(manual(base, length))
    nonce = f"{time.perf_counter_ns():x}"

    def prompt(identity, question):
        marker = tokenize(base, f"\nRequest-ID {identity}-{nonce}\n")
        suffix = tokenize(base, f"\nFrage: {question}\nAntwort:")
        return prefix + (marker + document if placement == "early" else document + marker) + suffix

    priming = prompt("A", "Wo steht, was in das Schichtprotokoll gehört?")
    target = prompt("B", "Welche Angaben dokumentiert die Zentrale bei Abweichungen?")
    shared = next((i for i, pair in enumerate(zip(priming, target)) if pair[0] != pair[1]), min(len(priming), len(target)))
    erase = base + "/slots/0?action=erase"
    results = {}
    for warm in ("warm", "cold") if order == "warm-first" else ("cold", "warm"):
        get_json(erase, {})
        if warm == "warm":
            emit({"kind": "status", "text": "Cache mit einer anderen Frage vorbereiten …"})
            completion(base, priming, reuse=True, count=1, emit=lambda _: None)
        emit({"kind": "phase", "run": warm})
        results[warm] = completion(base, target, reuse=warm == "warm", count=24, emit=emit)
    return {
        "kind": "result",
        "source": "live",
        "placement": placement,
        "order": order,
        "input_tokens": len(target),
        "common_prefix_tokens": shared,
        "cold": results["cold"],
        "warm": results["warm"],
    }


def moe_run(base, scenario, emit):
    return completion(base, MOE_PROMPTS[scenario], reuse=False, count=48, emit=emit)
