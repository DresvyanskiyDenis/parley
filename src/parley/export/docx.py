"""DOCX export via python-docx with minimal Markdown parsing."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .router import ExportRequest


def to_docx(req: ExportRequest, dest: Path) -> int:
    """Generate a Word document from the export request.

    Supports a minimal Markdown subset:
    - # → Heading 1, ## → Heading 2, ### → Heading 3
    - **bold**, *italic*
    - - bullets, 1. numbered lists
    - Code blocks (```)
    - Paragraphs

    Args:
        req: Export request with content and metadata.
        dest: Output .docx path.

    Returns:
        Number of bytes written.
    """
    from docx import Document

    doc = Document()

    # Metadata block as table
    if req.metadata:
        table = doc.add_table(rows=len(req.metadata), cols=2)
        table.style = "Light Grid Accent 1"
        for i, (key, value) in enumerate(req.metadata.items()):
            row = table.rows[i]
            row.cells[0].text = key
            row.cells[1].text = value

    # Parse and render summary
    _parse_markdown(doc, req.summary_markdown)

    # Parse and render transcript if available
    if req.transcript_markdown:
        doc.add_heading("Transcript", level=2)
        _parse_markdown(doc, req.transcript_markdown)

    doc.save(str(dest))
    return dest.stat().st_size


def _parse_markdown(doc: Any, markdown_text: str) -> None:
    """Parse Markdown text and add to document.

    Simple line-by-line parser:
    - # lines → headings
    - - lines → bullets
    - 1. lines → numbered
    - ``` blocks → code
    - Paragraphs → text with inline formatting
    """
    lines = markdown_text.split("\n")
    i = 0
    in_code_block = False
    code_lines: list[str] = []

    while i < len(lines):
        line = lines[i]

        # Code blocks
        if line.strip().startswith("```"):
            if in_code_block:
                # End code block
                code_text = "\n".join(code_lines)
                p = doc.add_paragraph(code_text)
                p.style = "Intense Quote"
                code_lines = []
                in_code_block = False
            else:
                # Start code block
                in_code_block = True
            i += 1
            continue

        if in_code_block:
            code_lines.append(line)
            i += 1
            continue

        # Headings
        if line.startswith("### "):
            doc.add_heading(line[4:].strip(), level=3)
            i += 1
            continue
        elif line.startswith("## "):
            doc.add_heading(line[3:].strip(), level=2)
            i += 1
            continue
        elif line.startswith("# "):
            doc.add_heading(line[2:].strip(), level=1)
            i += 1
            continue

        # Bullet list
        if line.strip().startswith("- "):
            p = doc.add_paragraph(line.strip()[2:], style="List Bullet")
            _apply_inline_formatting(p)
            i += 1
            continue

        # Numbered list
        if re.match(r"^\d+\.\s", line.strip()):
            text = re.sub(r"^\d+\.\s", "", line.strip())
            p = doc.add_paragraph(text, style="List Number")
            _apply_inline_formatting(p)
            i += 1
            continue

        # Empty lines
        if not line.strip():
            i += 1
            continue

        # Paragraphs
        p = doc.add_paragraph(line)
        _apply_inline_formatting(p)
        i += 1


def _apply_inline_formatting(p: Any) -> None:
    """Apply inline Markdown formatting to a paragraph.

    Supports:
    - **bold**
    - *italic*
    """
    text = p.text
    p.clear()

    # Match **bold** and *italic*
    pattern = re.compile(r"(\*\*(.+?)\*\*)|(\*(.+?)\*)")
    last_end = 0

    for match in pattern.finditer(text):
        # Add normal text before match
        if match.start() > last_end:
            p.add_run(text[last_end : match.start()])

        if match.group(1):  # **bold**
            run = p.add_run(match.group(2))
            run.bold = True
        elif match.group(3):  # *italic*
            run = p.add_run(match.group(4))
            run.italic = True

        last_end = match.end()

    # Add remaining text
    if last_end < len(text):
        p.add_run(text[last_end:])
