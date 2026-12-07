"""Environment-driven configuration for the portable Gradio shell."""

from __future__ import annotations

import base64
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

APP_ROOT: Path = Path(__file__).resolve().parent


def _env_str(key: str, default: str) -> str:
    raw = os.getenv(key)
    return raw if raw is not None and raw.strip() != "" else default


def _env_int(key: str, default: int) -> int:
    raw = os.getenv(key, "").strip()
    return int(raw) if raw else default


GATEWAY_URL: str = _env_str("LAB_GATEWAY_URL", "http://127.0.0.1:8000").rstrip("/")
GATEWAY_TOKEN: str = os.getenv("LAB_GATEWAY_TOKEN", "").strip()
KV_TIMEOUT: int = _env_int("LAB_KV_TIMEOUT", 900)
MOE_TIMEOUT: int = _env_int("LAB_MOE_TIMEOUT", 300)
TTS_TIMEOUT: int = _env_int("LAB_TTS_TIMEOUT", 300)
READ_TIMEOUT: int = _env_int("LAB_GATEWAY_READ_TIMEOUT", 30)

GRADIO_SERVER_NAME: str = _env_str("GRADIO_SERVER_NAME", "127.0.0.1")
GRADIO_SERVER_PORT: int = _env_int("GRADIO_SERVER_PORT", 7860)
AUDIO_CACHE = (300, 3600)  # Clean generated audio every 5 minutes, after one hour.
QUEUE_SIZE: int = max(1, min(5, _env_int("LAB_GRADIO_QUEUE_SIZE", 5)))

AUDIO_DIR: Path = APP_ROOT / "runtime_data" / "audio"
AUDIO_DIR.mkdir(parents=True, exist_ok=True)
SPEECH_RECORDING_DIR = os.getenv("LAB_GRADIO_SPEECH_RECORDING", "").strip()

GRADIO_UI_DIR: Path = APP_ROOT / "gradio_ui"
FONTS_DIR: Path = GRADIO_UI_DIR / "fonts"
LOGO_PATH: Path = GRADIO_UI_DIR / "scads_ci" / "logo.png"


def _auth_from_env() -> tuple[str, str] | None:
    raw = os.getenv("LAB_GRADIO_AUTH", "").strip()
    if not raw:
        return None
    username, separator, password = raw.partition(":")
    if not separator or not username or not password:
        raise SystemExit(
            "LAB_GRADIO_AUTH muss im Format 'benutzer:passwort' gesetzt sein."
        )
    return username, password


GRADIO_AUTH: tuple[str, str] | None = _auth_from_env()


def _data_url(path: Path, mime: str) -> str:
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def _build_global_css() -> str:
    barlow_url = _data_url(FONTS_DIR / "Barlow-SemiBold.woff2", "font/woff2")
    opensans_url = _data_url(FONTS_DIR / "OpenSans-Regular.woff2", "font/woff2")
    return (
        "@font-face {"
        "  font-family: 'Barlow';"
        f"  src: url('{barlow_url}') format('woff2');"
        "  font-weight: 600;"
        "  font-style: normal;"
        "  font-display: swap;"
        "}"
        "@font-face {"
        "  font-family: 'Open Sans';"
        f"  src: url('{opensans_url}') format('woff2');"
        "  font-weight: 400 700;"
        "  font-style: normal;"
        "  font-display: swap;"
        "}"
        "html, body, .gradio-container, .prose, .md, textarea, input, button {"
        "  font-family: 'Open Sans', system-ui, sans-serif !important;"
        "}"
        "h1, h2, h3, h4, h5, h6 {"
        "  font-family: 'Barlow', system-ui, sans-serif !important;"
        "  font-weight: 600 !important;"
        "  letter-spacing: 0.01em;"
        "}"
        ".gradio-container { width: 100% !important; max-width: none !important; }"
        "#lab-workspace { width: 100%; max-width: 1000px; margin-inline: auto; min-width: 0; }"
        ".lab-section { gap: .65rem; min-width: 0; }"
        ".lab-section + .lab-section { border-top: 1px solid #d9e2e8; padding-top: 1rem; }"
        ".lab-intro, .lab-context { max-width: 72ch; }"
        ".lab-intro h2 { color: #004b6f; margin-bottom: .3rem; }"
        ".lab-action { flex: 0 1 auto !important; max-width: 100%; min-height: 38px; padding-inline: .85rem; }"
        ".lab-table { max-width: 100%; min-width: 0; overflow-x: auto; }"
        ".lab-table table { margin-block: 0 !important; font-size: .88rem; }"
        ".lab-table th, .lab-table td { min-width: 4.5rem; }"
        "#lab-workspace .js-plotly-plot .modebar-container { display: none; }"
        "button.primary { background: #0074ac !important; color: #fff !important;"
        "  border: 1px solid #0074ac !important; }"
        "button.primary:hover { background: #005d8a !important;"
        "  border-color: #005d8a !important; }"
        "button.secondary { background: #fff !important; color: #004b6f !important;"
        "  border: 1px solid #0074ac !important; }"
        "button.secondary:hover { background: #e6f2f8 !important; }"
        ".lab-note { color: #4d5a61; font-size: .9rem; }"
        ".lab-note p { margin: .15rem 0; }"
        "button:focus-visible, input:focus-visible, textarea:focus-visible,"
        " select:focus-visible, summary:focus-visible {"
        "  outline: 3px solid #0074ac !important; outline-offset: 2px !important;"
        "}"
        "a:focus-visible { outline: 3px solid #0074ac; outline-offset: 2px; }"
        "@media (max-width: 720px) {"
        "  .gradio-container { padding: .6rem !important; }"
        "  .lab-intro h2 { font-size: 1.4rem; }"
        "}"
    )


GLOBAL_CSS: str = _build_global_css()

from gradio_ui.theme import theme  # noqa: E402

__all__ = [
    "APP_ROOT",
    "GATEWAY_URL",
    "GATEWAY_TOKEN",
    "KV_TIMEOUT",
    "MOE_TIMEOUT",
    "TTS_TIMEOUT",
    "READ_TIMEOUT",
    "GRADIO_SERVER_NAME",
    "GRADIO_SERVER_PORT",
    "QUEUE_SIZE",
    "AUDIO_DIR",
    "GRADIO_AUTH",
    "GLOBAL_CSS",
    "theme",
]
