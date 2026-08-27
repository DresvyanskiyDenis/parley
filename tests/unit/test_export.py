"""Unit tests for export module."""

from __future__ import annotations

import pytest
from pathlib import Path

from stenopad.export import ExportRequest, ExportError, export
from stenopad.export.markdown import to_markdown, to_confluence_markdown
from stenopad.export.text import to_text


@pytest.fixture
def sample_request() -> ExportRequest:
    """Sample export request for testing."""
    return ExportRequest(
        meeting_id="test-meeting-123",
        format="markdown",
        summary_markdown="# Summary\n\nThis is a **bold** summary.\n\n## Action Items\n\n- Item 1\n- Item 2",
        transcript_markdown="**Speaker A**: Hello\n**Speaker B**: World",
        metadata={
            "title": "Test Meeting",
            "date": "2026-05-17",
            "model": "qwen3.5:9b",
        },
    )


def test_to_markdown_basic(sample_request: ExportRequest) -> None:
    """Test basic Markdown export."""
    result = to_markdown(sample_request)

    # Should start with metadata block
    assert result.startswith("---")
    assert "title: Test Meeting" in result
    assert "date: 2026-05-17" in result
    assert "model: qwen3.5:9b" in result

    # Should include summary
    assert "# Summary" in result
    assert "This is a **bold** summary." in result
    assert "## Action Items" in result

    # Should include transcript section
    assert "## Transcript" in result
    assert "**Speaker A**: Hello" in result


def test_to_markdown_without_transcript() -> None:
    """Test Markdown export without transcript."""
    req = ExportRequest(
        meeting_id="test-123",
        format="markdown",
        summary_markdown="# Summary\n\nContent here.",
        transcript_markdown=None,
        metadata={"title": "Test"},
    )
    result = to_markdown(req)

    assert "# Summary" in result
    assert "## Transcript" not in result


def test_to_confluence_markdown(sample_request: ExportRequest) -> None:
    """Test Confluence-flavored Markdown export."""
    result = to_confluence_markdown(sample_request)

    # Metadata should be wrapped in {info} macro
    assert "{info}" in result
    assert "title: Test Meeting" in result

    # First heading should not have # prefix (title format)
    # The first # in the summary should be converted
    lines = result.split("\n")
    # Find the summary heading line - it should not have #
    found_summary = False
    for line in lines:
        if "Summary" in line and not line.startswith("#"):
            found_summary = True
            break
    assert found_summary, "Summary heading should not have # prefix in Confluence format"


def test_to_text_strips_formatting() -> None:
    """Test plain text export strips Markdown formatting."""
    req = ExportRequest(
        meeting_id="test-123",
        format="text",
        summary_markdown="# Title\n**bold** and *italic*\n- a\n- b\n1. one\n2. two",
        transcript_markdown=None,
        metadata={"title": "Test"},
    )
    result = to_text(req)

    # Should strip Markdown
    assert "# Title" not in result
    assert "Title" in result
    assert "**bold**" not in result
    assert "bold and italic" in result
    assert "• a" in result
    assert "• b" in result


def test_to_docx_basic(sample_request: ExportRequest, tmp_path: Path) -> None:
    """Test DOCX export."""
    from stenopad.export.docx import to_docx

    dest = tmp_path / "test.docx"
    bytes_written = to_docx(sample_request, dest)

    assert dest.exists()
    assert bytes_written > 0

    # Verify it can be reopened
    from docx import Document

    doc = Document(dest)
    # First paragraph should be from the metadata table or heading
    assert len(doc.paragraphs) > 0


def test_to_pdf_with_weasyprint(sample_request: ExportRequest, tmp_path: Path) -> None:
    """Test PDF export if weasyprint is available."""
    try:
        import weasyprint  # noqa: F401
    except (ImportError, OSError):
        pytest.skip("weasyprint not installed or system dependencies missing")

    from stenopad.export.pdf import to_pdf

    markdown_content = to_markdown(sample_request)
    dest = tmp_path / "test.pdf"

    bytes_written = to_pdf(markdown_content, dest)

    assert dest.exists()
    assert bytes_written > 1024  # PDF should be at least 1KB


def test_to_pdf_missing_weasyprint(
    sample_request: ExportRequest, tmp_path: Path, monkeypatch
) -> None:
    """Test PDF export raises ExportError if weasyprint is missing."""
    # Mock import to raise ImportError
    import builtins

    original_import = builtins.__import__

    def mock_import(name, *args, **kwargs):
        if name == "weasyprint":
            raise ImportError("No module named 'weasyprint'")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", mock_import)

    from stenopad.export.pdf import to_pdf

    markdown_content = to_markdown(sample_request)
    dest = tmp_path / "test.pdf"

    with pytest.raises(ExportError, match="weasyprint"):
        to_pdf(markdown_content, dest)


@pytest.mark.asyncio
async def test_export_router_markdown(sample_request: ExportRequest, tmp_path: Path) -> None:
    """Test export router dispatches markdown format."""
    result = await export(sample_request, tmp_path)

    assert result.path.exists()
    assert result.format == "markdown"
    assert result.path.suffix == ".md"
    assert result.bytes_written > 0

    content = result.path.read_text()
    assert "# Summary" in content


@pytest.mark.asyncio
async def test_export_router_confluence(sample_request: ExportRequest, tmp_path: Path) -> None:
    """Test export router dispatches confluence format."""
    sample_request.format = "confluence"
    result = await export(sample_request, tmp_path)

    assert result.path.exists()
    assert result.format == "confluence"
    assert result.path.name.endswith(".confluence.md")
    assert result.bytes_written > 0

    content = result.path.read_text()
    assert "{info}" in content


@pytest.mark.asyncio
async def test_export_router_text(sample_request: ExportRequest, tmp_path: Path) -> None:
    """Test export router dispatches text format."""
    sample_request.format = "text"
    result = await export(sample_request, tmp_path)

    assert result.path.exists()
    assert result.format == "text"
    assert result.path.suffix == ".txt"
    assert result.bytes_written > 0


@pytest.mark.asyncio
async def test_export_router_docx(sample_request: ExportRequest, tmp_path: Path) -> None:
    """Test export router dispatches docx format."""
    sample_request.format = "docx"
    result = await export(sample_request, tmp_path)

    assert result.path.exists()
    assert result.format == "docx"
    assert result.path.suffix == ".docx"
    assert result.bytes_written > 0


@pytest.mark.asyncio
async def test_export_router_pdf(sample_request: ExportRequest, tmp_path: Path) -> None:
    """Test export router dispatches pdf format."""
    try:
        import weasyprint  # noqa: F401
    except (ImportError, OSError):
        pytest.skip("weasyprint not installed or system dependencies missing")

    sample_request.format = "pdf"
    result = await export(sample_request, tmp_path)

    assert result.path.exists()
    assert result.format == "pdf"
    assert result.path.suffix == ".pdf"
    assert result.bytes_written > 1024


@pytest.mark.asyncio
async def test_export_creates_output_dir(sample_request: ExportRequest, tmp_path: Path) -> None:
    """Test export creates output directory if it doesn't exist."""
    out_dir = tmp_path / "nested" / "dir"
    assert not out_dir.exists()

    result = await export(sample_request, out_dir)

    assert out_dir.exists()
    assert result.path.parent == out_dir


@pytest.mark.asyncio
async def test_export_unknown_format(sample_request: ExportRequest, tmp_path: Path) -> None:
    """Test export raises ExportError for unknown format."""
    # Bypass Pydantic validation by setting the format directly
    sample_request.__dict__["format"] = "unknown"

    with pytest.raises(ExportError, match="Unknown format"):
        await export(sample_request, tmp_path)
