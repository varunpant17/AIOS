"""Report rendering for each :class:`OutputFormat` (ROADMAP §27).

Previously every report body was Markdown regardless of the requested format,
so ``html`` and ``json`` silently returned Markdown. Each format now produces
genuinely different output.
"""

from __future__ import annotations

import json
from html import escape

from app.research.types import Citation, OutputFormat, ReportSection


def _references_markdown(citations: list[Citation]) -> str:
    return "\n".join(
        f"{citation.marker} {citation.title}"
        + (f" — {citation.url}" if citation.url else "")
        for citation in citations
    )


def render_markdown(
    title: str,
    body: str,
    citations: list[Citation],
    *,
    include_references: bool,
) -> str:
    content = body.strip()
    if include_references and citations:
        content = f"{content}\n\n## References\n{_references_markdown(citations)}"
    return content


def render_html(
    title: str,
    body: str,
    citations: list[Citation],
    *,
    include_references: bool,
) -> str:
    """Render a standalone HTML document.

    All dynamic values are HTML-escaped; URLs are emitted as links only when
    they use an http(s) scheme, so a hostile ``javascript:`` URL cannot be
    injected into the output.
    """
    paragraphs = "\n".join(
        f"    <p>{escape(block.strip())}</p>"
        for block in body.strip().split("\n\n")
        if block.strip()
    )
    references = ""
    if include_references and citations:
        items = []
        for citation in citations:
            label = escape(f"{citation.marker} {citation.title}".strip())
            url = citation.url or ""
            if url.lower().startswith(("http://", "https://")):
                safe = escape(url, quote=True)
                items.append(f'      <li>{label} — <a href="{safe}">{safe}</a></li>')
            else:
                items.append(f"      <li>{label}</li>")
        joined = "\n".join(items)
        references = f"\n    <h2>References</h2>\n    <ul>\n{joined}\n    </ul>"
    return (
        "<!DOCTYPE html>\n"
        '<html lang="en">\n'
        "  <head>\n"
        '    <meta charset="utf-8">\n'
        f"    <title>{escape(title)}</title>\n"
        "  </head>\n"
        "  <body>\n"
        f"    <h1>{escape(title)}</h1>\n"
        f"{paragraphs}"
        f"{references}\n"
        "  </body>\n"
        "</html>"
    )


def render_json(
    title: str,
    body: str,
    citations: list[Citation],
    sections: list[ReportSection],
    *,
    include_references: bool,
) -> str:
    payload = {
        "title": title,
        "body": body.strip(),
        "sections": [
            {"heading": section.heading, "body": section.body} for section in sections
        ],
        "references": (
            [
                {
                    "marker": citation.marker,
                    "title": citation.title,
                    "url": citation.url,
                    "source_id": citation.source_id,
                }
                for citation in citations
            ]
            if include_references
            else []
        ),
    }
    return json.dumps(payload, indent=2, ensure_ascii=False)


def render(
    output_format: OutputFormat,
    *,
    title: str,
    body: str,
    citations: list[Citation],
    sections: list[ReportSection],
    include_references: bool = True,
) -> str:
    """Render the report body in the requested output format."""
    if output_format is OutputFormat.HTML:
        return render_html(title, body, citations, include_references=include_references)
    if output_format is OutputFormat.JSON:
        return render_json(
            title, body, citations, sections, include_references=include_references
        )
    return render_markdown(title, body, citations, include_references=include_references)
