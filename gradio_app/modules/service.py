"""Shared gateway and run registry for the Gradio process."""

from modules.gateway import Gateway, JobRegistry

GATEWAY = Gateway()
JOBS = JobRegistry()


def session_key(request) -> str:
    return getattr(request, "session_hash", None) or "local"
