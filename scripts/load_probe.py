"""Send concurrent test requests and report end-to-end wait and completion."""

import argparse
import json
import sys
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from itertools import repeat
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from runtime import clock, ms, request

TESTS = {
    "kv": ("/api/kv", {"task_id": "aime25-11"}),
    "moe": ("/api/moe", {"task_id": "assistant-brief"}),
    "sopro": ("/api/tts/sopro", {"text": "Die Leitstelle hat deine Rückfrage notiert.", "mode": "stream"}),
    "omnivoice": ("/api/tts/omnivoice", {"text": "Die Leitstelle hat deine Rückfrage notiert.", "mode": "batch"}),
}


def run(base, test):
    path, data = TESTS[test]
    start = clock()
    first = None
    completed = False
    try:
        with request(base + path, data, timeout=240) as response:
            for line in response:
                event = json.loads(line)
                if event["kind"] in ("first", "audio", "variant_result") and first is None:
                    first = ms(clock() - start)
                if event["kind"] == "error":
                    return {"station": test, "error": event["text"], "elapsed_ms": ms(clock() - start)}
                completed |= event["kind"] in ("result", "run")
    except urllib.error.HTTPError as error:
        try:
            detail = json.loads(error.read().decode()).get("error") or str(error)
        except (ValueError, OSError):
            detail = str(error)
        return {"station": test, "error": detail, "elapsed_ms": ms(clock() - start)}
    except (OSError, ValueError) as error:
        return {"station": test, "error": str(error), "elapsed_ms": ms(clock() - start)}
    return {"station": test, "ok": completed, "first_ms": first, "elapsed_ms": ms(clock() - start)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--station", choices=("tts", "all", *TESTS), required=True)
    parser.add_argument("--clients", default=5, type=int, choices=range(1, 6), metavar="1..5")
    args = parser.parse_args()
    tests = {
        "tts": ("sopro", "omnivoice"),
        "all": tuple(TESTS),
    }.get(args.station, (args.station,)) * args.clients
    with ThreadPoolExecutor(max_workers=len(tests)) as pool:
        results = list(pool.map(run, repeat(args.base.rstrip("/")), tests))
    print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0 if all(item.get("ok") for item in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
