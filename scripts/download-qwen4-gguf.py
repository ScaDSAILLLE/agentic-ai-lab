#!/usr/bin/env python3
"""Download the Unsloth Qwen4-35B-A3B GGUF used by the GPU-only reference probe."""

import os
from pathlib import Path

from huggingface_hub import hf_hub_download

REPO = "unsloth/Qwen4-35B-A3B-GGUF"
FILES = (
    "UD-Q4_K_XL/Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf",
    "UD-Q4_K_XL/Qwen4-35B-A3B-UD-Q4_K_XL-00002-of-00002.gguf",
)


def main():
    target = Path(os.getenv("QWEN4_GGUF_DIR", Path.home() / "models" / "qwen4-gguf"))
    target.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        print(f"downloading {name}", flush=True)
        path = hf_hub_download(
            repo_id=REPO,
            filename=name,
            local_dir=str(target),
            resume_download=True,
        )
        print(f"ready {path}", flush=True)


if __name__ == "__main__":
    main()
