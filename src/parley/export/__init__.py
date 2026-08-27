"""Multi-format export for meeting summaries and transcripts.

Supported formats:
- markdown: Standard Markdown with metadata block
- confluence: Confluence-flavored Markdown with {info} macros
- pdf: Markdown → HTML → PDF via weasyprint (requires system libs; optional)
- docx: Microsoft Word document via python-docx
- text: Plain text (Markdown formatting stripped)

weasyprint requires cairo/pango system libraries. If unavailable, PDF export
will raise ExportError at runtime.
"""

from __future__ import annotations

__all__ = [
    "ExportFormat",
    "ExportRequest",
    "ExportResult",
    "ExportError",
    "export",
]

from .router import ExportError, ExportFormat, ExportRequest, ExportResult, export
