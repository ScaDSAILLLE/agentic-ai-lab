"""Small, shared building blocks for the workshop stations."""

import gradio as gr

LIVE_EVENT = {
    "concurrency_id": "workshop-live",
    "concurrency_limit": 1,
    "api_visibility": "private",
    "show_progress": "minimal",
}
READ_EVENT = {"queue": False, "api_visibility": "private", "show_progress": "hidden"}


def intro(question: str, abstract: str) -> None:
    gr.Markdown(f"## {question}\n\n{abstract}", elem_classes=["lab-intro"])


def primary(label: str) -> gr.Button:
    return gr.Button(label, variant="primary", size="sm", elem_classes=["lab-action"])


def table() -> gr.Markdown:
    # These are tiny, read-only comparisons; a semantic table is easier to read
    # and navigate than a virtualized spreadsheet with editing controls.
    return gr.Markdown(visible=False, elem_classes=["lab-table"])


def table_update(headers: list[str], rows: list[list[str]]) -> dict:
    lines = [headers, ["---"] * len(headers), *rows]
    value = "\n".join("| " + " | ".join(row) + " |" for row in lines) if rows else ""
    return gr.update(value=value, visible=bool(rows))


def context(assessment: str, takeaway: str, links: str) -> None:
    with gr.Column(elem_classes=["lab-section"]):
        gr.Markdown(
            f"### Wissenschaftliche Einordnung\n\n{assessment}\n\n"
            f"**Zum Mitnehmen:** {takeaway}", elem_classes=["lab-context"],
        )
        with gr.Accordion("Weiterlesen", open=False):
            gr.Markdown(links)
