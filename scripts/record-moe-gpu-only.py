#!/usr/bin/env python3
"""Measure the GPU-only llama.cpp reference for the MoE station."""

import argparse
import json
import time
import urllib.request
from pathlib import Path
from sys import path

ROOT = Path(__file__).resolve().parents[1]
path.insert(0, str(ROOT))
from workshop_tasks import MOE_TASK


def stream(url, model, model_label, task, timeout):
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": task["prompt"]}],
        "temperature": 0,
        "top_p": 1,
        "max_tokens": task["max_output_tokens"],
        "stream": True,
        "stream_options": {"include_usage": True},
        "reasoning_effort": "off",
    }
    request = urllib.request.Request(
        url.rstrip("/") + "/v1/chat/completions",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    started = time.perf_counter()
    first = None
    answer = []
    reasoning = []
    usage = {}
    finish = None
    with urllib.request.urlopen(request, timeout=timeout) as response:
        for raw in response:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if not data or data == "[DONE]":
                continue
            event = json.loads(data)
            if isinstance(event.get("usage"), dict):
                usage.update(event["usage"])
            for choice in event.get("choices") or []:
                if choice.get("finish_reason"):
                    finish = choice["finish_reason"]
                delta = choice.get("delta") or {}
                if delta.get("content"):
                    if first is None:
                        first = time.perf_counter()
                    answer.append(delta["content"])
                reasoning_text = delta.get("reasoning_content") or delta.get("reasoning")
                if reasoning_text:
                    if first is None:
                        first = time.perf_counter()
                    reasoning.append(reasoning_text)
    total = time.perf_counter() - started
    if first is None:
        raise SystemExit("no text received")
    tokens = usage.get("completion_tokens")
    ttft = first - started
    decode = round((tokens - 1) / (total - ttft), 2) if tokens and tokens > 1 and total > ttft else None
    return {
        "task_id": task["id"],
        "placement_id": "gpu-only",
        "label": "A · llama.cpp GPU-only",
        "backend": "llama.cpp b13032 · CUDA 12.8",
        "model": model,
        "status": "truncated" if finish == "length" else "complete",
        "finish_reason": finish,
        "ttft_ms": round(ttft * 1000, 1),
        "elapsed_ms": round(total * 1000, 1),
        "decode_tps": decode,
        "decode_tps_source": "usage",
        "prompt_tokens": usage.get("prompt_tokens"),
        "answer_tokens": tokens,
        "answer": "".join(answer).strip(),
        "reasoning": "".join(reasoning).strip() or None,
        "reference_answer": task["reference"],
        "evaluation": task["evaluation"],
        "metrics_source": "llama.cpp Streaming-Usage",
        "source": "live",
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8083")
    parser.add_argument("--model", default="qwen4")
    parser.add_argument("--model-label", default="Qwen4-35B-A3B UD-Q4_K_XL")
    parser.add_argument("--task", default=MOE_TASK["id"])
    parser.add_argument("--out", default="/tmp/moe-gpu-only.json")
    parser.add_argument("--timeout", type=int, default=900)
    args = parser.parse_args()
    task = MOE_TASK if args.task == MOE_TASK["id"] else None
    if task is None:
        raise SystemExit(f"unknown task: {args.task}")
    result = stream(args.url, args.model, args.model_label, task, args.timeout)
    Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: result[key] for key in ("status", "ttft_ms", "decode_tps", "answer_tokens")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
