"""Record MoE comparisons or prepare tracing input for the browser simulation."""

import argparse
import json
import statistics
import struct
import subprocess
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from inference import MOE_PROMPTS, completion
from runtime import get_json

STATION = ROOT / "apps" / "moe-strata"
PROFILE = (
    "Schreibe einen kurzen Eintrag für das Schichtjournal. Beschreibe eine ausgefallene Anzeige, "
    "die Beobachtung beim Neustart und eine Rückfrage an die Bereitschaft.\nProtokoll:"
)
PROMPTS = {**MOE_PROMPTS, "profil": PROFILE}


def nvidia_smi(gpu, field):
    result = subprocess.run(
        ["nvidia-smi", "-i", gpu, f"--query-gpu={field}", "--format=csv,noheader,nounits"],
        capture_output=True, check=True, text=True, timeout=5,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return result.stdout.strip()


def measure(base, scenario, gpu):
    stop = threading.Event()
    usage = []

    def sample():
        while not stop.is_set():
            try:
                usage.append(float(nvidia_smi(gpu, "memory.used")))
            except (OSError, ValueError, subprocess.SubprocessError):
                return
            stop.wait(0.25)

    monitor = threading.Thread(target=sample, daemon=True)
    monitor.start()
    try:
        result = completion(base, PROMPTS[scenario], reuse=False, count=48, emit=lambda event: None)
    finally:
        stop.set()
        monitor.join()
    del result["answer"]
    if not isinstance(result["decode_tps"], (int, float)):
        raise ValueError("Keine Decode-Timings vom Server erhalten.")
    result["vram_peak_mib"] = max(usage) if usage else None
    return result


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def record(args):
    groups = list(MOE_PROMPTS) if args.scenario == "all" else [args.scenario]
    base = args.url.rstrip("/")
    props = get_json(base + "/props")
    gpu_name = nvidia_smi(args.gpu, "name")
    saved = json.loads(args.out.read_text(encoding="utf-8")) if args.out.exists() else []
    for scenario in groups:
        for _ in range(args.warmups):
            completion(base, PROMPTS[scenario], reuse=False, count=48, emit=lambda event: None)
        runs = []
        for index in range(args.rounds):
            result = measure(base, scenario, args.gpu)
            runs.append(result)
            print(f"{scenario} {index + 1}/{args.rounds}: {result['decode_tps']:.1f} Token/s", flush=True)
        speeds = [r["decode_tps"] for r in runs]
        vram = [r["vram_peak_mib"] for r in runs if r["vram_peak_mib"] is not None]
        item = {
            "source": "recorded",
            "recorded_utc": datetime.now(timezone.utc).isoformat(),
            "mode": args.mode,
            "scenario": scenario,
            "build": args.build,
            "model": args.model,
            "gpu": gpu_name,
            "gpu_selector": args.gpu,
            "launch_settings": args.settings,
            "context": props.get("default_generation_settings", {}).get("n_ctx"),
            "warmups": args.warmups,
            "decode_median": round(statistics.median(speeds), 2),
            "decode_min": min(speeds),
            "decode_max": max(speeds),
            "vram_peak_median_mib": statistics.median(vram) if vram else None,
            "runs": runs,
        }
        saved = [x for x in saved if (x["mode"], x["scenario"]) != (args.mode, scenario)] + [item]
        write_json(args.out, saved)


def routing(path):
    # The binary layout mirrors scripts/moe-cache-tune.py from the selected llama.cpp build.
    data = path.read_bytes()
    if data[:4] != b"MCT1":
        raise ValueError(f"{path}: kein MCT1-Trace")
    offset = 4

    def take(form):
        nonlocal offset
        form = "<" + form
        values = struct.unpack_from(form, data, offset)
        offset += struct.calcsize(form)
        return values

    _, _, groups = take("3I")
    layers = {}
    for _ in range(groups):
        _, _, count = take("3I")
        group_layers = take(f"{count}I")
        take("2d")
        take("3Q")
        tensors, = take("I")
        size = sum(take(f"{tensors}Q"))
        layers.update({layer: size for layer in group_layers})

    rows = []
    while offset < len(data):
        layer, used, count = take("3i")
        if count < 0:
            raise ValueError(f"{path}: ungültiger MCT1-Datensatz")
        experts = take(f"{count}i")
        if count == used and used > 0 and layer in layers:
            rows.append([layer, list(experts)])
    if not rows:
        raise ValueError(f"{path}: keine Single-Token-Expertzugriffe gefunden")
    return layers, rows[:12000]


def trace(args):
    layers, profile = routing(args.profile)
    workloads = {}
    for name in MOE_PROMPTS:
        observed, rows = routing(getattr(args, name))
        if observed != layers:
            raise ValueError("Die Traces müssen vom gleichen Modell und Layer-Offload stammen.")
        workloads[name] = rows
    write_json(args.out, {
        "source": "recorded-routing", "profile": profile, "workloads": workloads, "layer_bytes": layers,
    })
    print(args.out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="command", required=True)
    benchmark = modes.add_parser("record")
    benchmark.add_argument("--url", default="http://127.0.0.1:8082")
    benchmark.add_argument("--gpu", required=True, help="NVIDIA UUID oder nvidia-smi-Index")
    benchmark.add_argument("--mode", choices=("gpu", "ram", "cache"), required=True)
    benchmark.add_argument("--scenario", choices=("all", *PROMPTS), default="all")
    benchmark.add_argument("--rounds", default=5, type=int)
    benchmark.add_argument("--warmups", default=1, type=int)
    benchmark.add_argument("--build", required=True)
    benchmark.add_argument("--model", default="Qwen3-30B-A3B-Q4_K_M.gguf")
    benchmark.add_argument("--settings", default="")
    benchmark.add_argument("--out", default=STATION / "benchmark.local.json", type=Path)
    converter = modes.add_parser("trace")
    for option in ("profile", *MOE_PROMPTS):
        converter.add_argument("--" + option, required=True, type=Path)
    converter.add_argument("--out", default=STATION / "trace.local.json", type=Path)
    args = parser.parse_args()
    if args.command == "record":
        if args.rounds < 1 or args.warmups < 0:
            parser.error("Mindestens eine Wiederholung und nichtnegative Warm-up-Anzahl benötigt.")
        record(args)
    else:
        trace(args)


if __name__ == "__main__":
    main()
