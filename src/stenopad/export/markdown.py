"""Markdown export: standard and Confluence-flavored variants."""

from __future__ import annotations

from .router import ExportRequest


def to_markdown(req: ExportRequest) -> str:
    """Generate standard Markdown export.

    Format:
    - Metadata block (--- delimited)
    - Summary content
    - Transcript section (if available)

    Args:
        req: Export request with content and metadata.

    Returns:
        Markdown string.
    """
    lines = ["---"]
    for key, value in req.metadata.items():
        lines.append(f"{key}: {value}")
    lines.append("---")
    lines.append("")
    lines.append(req.summary_markdown.strip())

    if req.transcript_markdown:
        lines.append("")
        lines.append("## Transcript")
        lines.append("")
        lines.append(req.transcript_markdown.strip())

    return "\n".join(lines)


def to_confluence_markdown(req: ExportRequest) -> str:
    """Generate Confluence-flavored Markdown export.

    Differences from standard Markdown:
    - Uses {info} macros for callouts
    - First heading becomes page title (no # prefix)

    Args:
        req: Export request with content and metadata.

    Returns:
        Confluence-flavored Markdown string.
    """
    content = to_markdown(req)

    # Wrap metadata block in {info} macro
    lines = content.split("\n")
    if lines[0] == "---":
        meta_end = next((i for i, line in enumerate(lines[1:], start=1) if line == "---"), -1)
        if meta_end > 0:
            meta_lines = lines[1:meta_end]
            rest_lines = lines[meta_end + 1 :]
            lines = ["{info}", *meta_lines, "{info}", *rest_lines]
        else:
            lines = content.split("\n")

    # Replace first # heading with title format
    for i, line in enumerate(lines):
        if line.startswith("# "):
            lines[i] = line[2:].strip()
            break

    return "\n".join(lines)
