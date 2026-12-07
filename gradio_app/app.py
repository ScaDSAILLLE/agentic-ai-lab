"""Portable Gradio shell for the Agentic AI Performance Lab.

Run from this directory::

    uv run app.py
    uv run app.py --share

The Gradio process is only an HTTP client for the tested gateway. It does
not start models, workers, or the gateway itself.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import gradio as gr

import config
from gradio_ui.header import render_global_header
from gradio_ui.strata_tab import build_strata_tab
from gradio_ui.triattention_tab import build_triattention_tab
from gradio_ui.tts_tab import build_tts_tab
from modules.gateway import GatewayError
from modules.speech import capture_recording


def build_demo() -> gr.Blocks:
    with gr.Blocks(
        title="Agentic AI Performance Lab",
        fill_height=False,
    ) as demo:
        with gr.Column(elem_id="lab-workspace"):
            render_global_header()
            with gr.Tabs(selected="triattention"):
                build_triattention_tab()
                build_strata_tab()
                build_tts_tab()
    return demo


demo = build_demo()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--share",
        action="store_true",
        help="Gradio-Sharing aktivieren (share=True).",
    )
    parser.add_argument(
        "--host",
        default=config.GRADIO_SERVER_NAME,
        help="Bind-Adresse, Standard 127.0.0.1.",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=config.GRADIO_SERVER_PORT,
        help="Port, Standard 7860.",
    )
    parser.add_argument("--record-speech", type=Path, metavar="NEUER_ORDNER",
                        help="Die feste Workshop-Ansage als lokale Aufzeichnung speichern.")
    args = parser.parse_args()
    if args.record_speech:
        try:
            capture_recording(args.record_speech)
        except (GatewayError, OSError) as exc:
            parser.exit(1, f"Aufzeichnung fehlgeschlagen: {exc}\n")
        print(f"Aufzeichnung gespeichert: {args.record_speech}")
        return

    demo.queue(
        default_concurrency_limit=1,
        max_size=config.QUEUE_SIZE,
    )
    demo.launch(
        server_name=args.host,
        server_port=args.port,
        share=args.share,
        auth=config.GRADIO_AUTH,
        auth_message="Agentic AI Performance Lab · Zugang nur für den Workshop.",
        theme=config.theme,
        css=config.GLOBAL_CSS,
        allowed_paths=[str(config.AUDIO_DIR)],
        favicon_path=str(config.LOGO_PATH),
        footer_links=[],
        show_error=False,
    )


if __name__ == "__main__":
    main()
