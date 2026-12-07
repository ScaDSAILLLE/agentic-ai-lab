"""Compact ScaDS.AI header with the original logo and bundled brand assets."""

from __future__ import annotations

import base64
from pathlib import Path

import gradio as gr

_HEADER_STYLE = """
#scads-header {
    display: flex;
    align-items: center;
    gap: 1rem;
    margin: 0 0 0.8rem 0;
    flex-wrap: wrap;
}
#scads-logo {
    height: 46px;
    width: auto;
}
#scads-header-text {
    flex: 1;
    min-width: 0;
}
#scads-header-text h1 {
    margin: 0;
    color: #004b6f;
    font-size: 2.05rem;
    line-height: 1.15;
}
#scads-header-text p {
    margin: 0.2rem 0 0 0;
    color: #33424a;
    font-size: 0.98rem;
}
@media (max-width: 640px) {
    #scads-header {
        display: grid;
        grid-template-columns: auto minmax(0, 1fr);
        gap: 0.5rem 0.8rem;
    }
    #scads-logo {
        height: 38px;
    }
    #scads-header-text h1 {
        font-size: 1.55rem;
    }
    #scads-header-text {
        display: contents;
    }
    #scads-header-text p {
        grid-column: 1 / -1;
        font-size: 0.9rem;
    }
}
"""


def render_global_header(
    title: str = "Agentic AI Performance Lab",
    tagline: str = (
        "Untersuche, wie Cache-Budget, Modellplatzierung und Audioausgabe "
        "die Reaktionszeit eines lokalen Assistenten beeinflussen."
    ),
) -> None:
    logo_path = Path(__file__).parent / "scads_ci" / "logo.png"
    logo_base64 = base64.b64encode(logo_path.read_bytes()).decode("ascii")
    gr.HTML(
        f"""
        <style>{_HEADER_STYLE}</style>
        <div id="scads-header">
            <img id="scads-logo" src="data:image/png;base64,{logo_base64}"
                 alt="ScaDS.AI Logo">
            <div id="scads-header-text">
                <h1>{title}</h1>
                <p>{tagline}</p>
            </div>
        </div>
        """
    )
