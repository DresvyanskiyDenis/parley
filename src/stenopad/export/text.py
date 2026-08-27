"""Plain text export: strip Markdown formatting."""

from __future__ import annotations

import re

from .router import ExportRequest


def to_text(req: ExportRequest) -> str:
    """Convert export request to plain text.

    Strips Markdown formatting:
    - # headings → plain text
    - **bold** → bold
    - *italic* → italic
    - - bullets → • bullets
    - 1. numbered → numbered
    - Code blocks → plain text

    Args:
        req: Export request with content and metadata.

    Returns:
        Plain text string.
    """
    lines = []

    # Metadata block
    if req.metadata:
        for key, value in req.metadata.items():
            lines.append(f"{key}: {value}")
        lines.append("")

    # Summary
    lines.append(_strip_markdown(req.summary_markdown))

    # Transcript
    if req.transcript_markdown:
        lines.append("")
        lines.append("Transcript")
        lines.append("")
        lines.append(_strip_markdown(req.transcript_markdown))

    return "\n".join(lines)


def _strip_markdown(text: str) -> str:
    """Strip Markdown formatting from text.

    Args:
        text: Markdown text.

    Returns:
        Plain text with Markdown formatting removed.
    """
    lines = text.split("\n")
    result: list[str] = []

    in_code_block = False
    for line in lines:
        # Code blocks
        if line.strip().startswith("```"):
            in_code_block = not in_code_block
            continue

        if in_code_block:
            result.append(line)
            continue

        # Headings
        line = re.sub(r"^#{1,6}\s+", "", line)

        # Bold and italic
        line = re.sub(r"\*\*(.+?)\*\*", r"\1", line)
        line = re.sub(r"\*(.+?)\*", r"\1", line)

        # Bullet lists
        line = re.sub(r"^-\s+", "• ", line)

        # Numbered lists
        line = re.sub(r"^\d+\.\s+", "", line)

        # Code inline
        line = re.sub(r"`(.+?)`", r"\1", line)

        result.append(line)

    return "\n".join(result)
