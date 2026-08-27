"""Export router: dispatches export requests by format."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel

ExportFormat = Literal["markdown", "pdf", "docx", "text", "confluence"]


class ExportRequest(BaseModel):
    """Export request payload."""

    meeting_id: str
    format: ExportFormat
    summary_markdown: str
    transcript_markdown: str | None = None
    metadata: dict[str, str] = {}


class ExportResult(BaseModel):
    """Export result."""

    path: Path
    format: ExportFormat
    bytes_written: int


class ExportError(Exception):
    """Raised when export fails."""

    pass


async def export(req: ExportRequest, out_dir: Path) -> ExportResult:
    """Dispatch export request to the appropriate format handler.

    Args:
        req: Export request with meeting_id, format, content, and metadata.
        out_dir: Output directory. Created if it doesn't exist.

    Returns:
        ExportResult with path, format, and bytes written.

    Raises:
        ExportError: If the export fails (e.g., weasyprint not installed).
    """
    out_dir.mkdir(parents=True, exist_ok=True)

    if req.format == "markdown":
        from .markdown import to_markdown

        ext = "md"
        content = to_markdown(req)
        path = out_dir / f"{req.meeting_id}.{ext}"
        path.write_text(content, encoding="utf-8")
        return ExportResult(path=path, format=req.format, bytes_written=path.stat().st_size)

    elif req.format == "confluence":
        from .markdown import to_confluence_markdown

        ext = "confluence.md"
        content = to_confluence_markdown(req)
        path = out_dir / f"{req.meeting_id}.{ext}"
        path.write_text(content, encoding="utf-8")
        return ExportResult(path=path, format=req.format, bytes_written=path.stat().st_size)

    elif req.format == "pdf":
        from .pdf import to_pdf
        from .markdown import to_markdown

        ext = "pdf"
        markdown_content = to_markdown(req)
        path = out_dir / f"{req.meeting_id}.{ext}"
        bytes_written = to_pdf(markdown_content, path)
        return ExportResult(path=path, format=req.format, bytes_written=bytes_written)

    elif req.format == "docx":
        from .docx import to_docx

        ext = "docx"
        path = out_dir / f"{req.meeting_id}.{ext}"
        bytes_written = to_docx(req, path)
        return ExportResult(path=path, format=req.format, bytes_written=bytes_written)

    elif req.format == "text":
        from .text import to_text

        ext = "txt"
        content = to_text(req)
        path = out_dir / f"{req.meeting_id}.{ext}"
        path.write_text(content, encoding="utf-8")
        return ExportResult(path=path, format=req.format, bytes_written=path.stat().st_size)

    else:
        raise ExportError(f"Unknown format: {req.format}")
