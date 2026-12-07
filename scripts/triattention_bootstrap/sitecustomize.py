"""Bootstrap TriAttention and record KV-compression events in vLLM processes."""
import json
import os
import sys


def _bootstrap() -> None:
    if os.environ.get("TRIATTN_AUTOLOAD", "1") == "0":
        return
    if os.environ.get("ENABLE_TRIATTENTION", "1") == "0":
        return
    try:
        import torch  # noqa: F401
    except Exception:
        return
    try:
        from triattention.vllm.plugin import register_triattention_backend
    except ModuleNotFoundError:
        root = "/home/livinglab/tools/triattention"
        if os.path.isdir(root) and root not in sys.path:
            sys.path.append(root)
        from triattention.vllm.plugin import register_triattention_backend
    register_triattention_backend()

    events_path = os.environ.get("LAB_TRIATTN_EVENTS_LOG")
    if not events_path:
        return
    from triattention.vllm.runtime.runner import TriAttentionModelRunner

    original = TriAttentionModelRunner._execute_compression_actions

    def _record_actions(self, scheduler_output, signals):
        result = original(self, scheduler_output, signals)
        events = getattr(self, "_pending_compression_events", None) or []
        if events:
            with open(events_path, "a", encoding="utf-8") as handle:
                for event in events:
                    handle.write(json.dumps(event, ensure_ascii=False, default=str) + "\n")
        return result

    TriAttentionModelRunner._execute_compression_actions = _record_actions


try:
    _bootstrap()
except Exception:
    pass
