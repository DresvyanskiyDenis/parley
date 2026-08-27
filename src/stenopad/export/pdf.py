"""PDF export via markdown → HTML → PDF (weasyprint)."""

from __future__ import annotations

from pathlib import Path

from .router import ExportError

# Export stylesheet — Stenopad's own palette (see web/src/styles/tokens.css), so a
# PDF and the app look like the same product.
_REPORT_CSS = """
@import url('https://fonts.googleapis.com/css2?family=Roboto:wght@400;700&display=swap');

body {
    font-family: 'Roboto', 'Helvetica Neue', Arial, sans-serif;
    font-size: 11pt;
    line-height: 1.6;
    color: #333;
    max-width: 800px;
    margin: 2cm auto;
    padding: 0 1cm;
}

h1, h2, h3, h4, h5, h6 {
    color: #14120F;  /* --ink-900 */
    font-weight: 700;
    margin-top: 1.5em;
    margin-bottom: 0.5em;
}

h1 {
    font-size: 24pt;
    border-bottom: 3px solid #2B5FD9;  /* --accent */
    padding-bottom: 0.3em;
}

h2 {
    font-size: 18pt;
    border-bottom: 2px solid #e0e0e0;
    padding-bottom: 0.2em;
}

h3 {
    font-size: 14pt;
}

code {
    font-family: 'Courier New', Courier, monospace;
    background-color: #f4f4f4;
    padding: 0.2em 0.4em;
    border-radius: 3px;
    font-size: 10pt;
}

pre {
    background-color: #f4f4f4;
    border-left: 4px solid #14120F;
    padding: 1em;
    overflow-x: auto;
    font-family: 'Courier New', Courier, monospace;
    font-size: 9pt;
    line-height: 1.4;
}

pre code {
    background: none;
    padding: 0;
}

ul, ol {
    margin-left: 1.5em;
}

li {
    margin-bottom: 0.5em;
}

a {
    color: #14120F;
    text-decoration: underline;
}

blockquote {
    border-left: 4px solid #2B5FD9;
    padding-left: 1em;
    margin-left: 0;
    color: #555;
    font-style: italic;
}

table {
    border-collapse: collapse;
    width: 100%;
    margin: 1em 0;
}

th, td {
    border: 1px solid #ddd;
    padding: 0.5em;
    text-align: left;
}

th {
    background-color: #14120F;
    color: white;
    font-weight: 700;
}

hr {
    border: none;
    border-top: 2px solid #e0e0e0;
    margin: 2em 0;
}
"""


def to_pdf(markdown_text: str, dest: Path) -> int:
    """Convert Markdown to PDF using weasyprint.

    Args:
        markdown_text: Markdown content.
        dest: Output PDF path.

    Returns:
        Number of bytes written.

    Raises:
        ExportError: If weasyprint is not installed or conversion fails.
    """
    try:
        from markdown_it import MarkdownIt
        import weasyprint
    except ImportError as e:
        raise ExportError(f"weasyprint or markdown-it-py not installed: {e}") from e

    try:
        md = MarkdownIt()
        html_body = md.render(markdown_text)
        full_html = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<style>{_REPORT_CSS}</style>
</head>
<body>
{html_body}
</body>
</html>
"""
        weasyprint.HTML(string=full_html).write_pdf(dest)
        return dest.stat().st_size
    except Exception as e:
        raise ExportError(f"PDF generation failed: {e}") from e
