"""Turn uploaded files into plain text: text, Markdown, Word (.docx) and PDF."""

import io

import docx
from pypdf import PdfReader
from pypdf.errors import PdfReadError

CONTENT_TYPES = {
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".pdf": "application/pdf",
}


class UnreadableDocument(ValueError):
    pass


def extract_text(raw: bytes, extension: str) -> str:
    """Plain text of the file. Raises UnreadableDocument with a message for the author."""
    if extension in (".txt", ".md"):
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise UnreadableDocument("File must be UTF-8 text") from exc
    if extension == ".docx":
        try:
            document = docx.Document(io.BytesIO(raw))
        except Exception as exc:  # python-docx raises several types for broken files
            raise UnreadableDocument("Could not read this Word file") from exc
        parts = [p.text for p in document.paragraphs]
        for table in document.tables:
            for row in table.rows:
                parts.append(" | ".join(cell.text for cell in row.cells))
        return "\n".join(parts).strip()
    if extension == ".pdf":
        try:
            reader = PdfReader(io.BytesIO(raw))
            text = "\n\n".join(page.extract_text() or "" for page in reader.pages).strip()
        except (PdfReadError, ValueError) as exc:
            raise UnreadableDocument("Could not read this PDF") from exc
        if not text:
            raise UnreadableDocument("This PDF has no text layer (is it a scan?)")
        return text
    raise UnreadableDocument(f"Unsupported file type {extension}")
