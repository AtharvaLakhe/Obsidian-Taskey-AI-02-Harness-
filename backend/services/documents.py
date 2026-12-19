"""Plain text from an uploaded trip document. Local only, no network."""
from __future__ import annotations

import io
import re
from pathlib import PurePath

MAX_BYTES = 2 * 1024 * 1024
MAX_CHARS = 20_000
KINDS = {".txt": "txt", ".md": "md", ".markdown": "md", ".pdf": "pdf", ".docx": "docx"}


class DocumentError(ValueError):
    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


def kind_of(name: str) -> str:
    kind = KINDS.get(PurePath(name or "").suffix.casefold())
    if not kind:
        raise DocumentError("Upload a .txt, .md, .pdf or .docx file with your list of places.", 415)
    return kind


def _pdf(data: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception:
            raise DocumentError("This PDF is password protected. Export it without a password.") from None
    return "\n".join((page.extract_text() or "") for page in reader.pages)


def _docx(data: bytes) -> str:
    import docx

    doc = docx.Document(io.BytesIO(data))
    lines = [p.text for p in doc.paragraphs]
    for table in doc.tables:
        for row in table.rows:
            lines.append(" | ".join(cell.text.strip() for cell in row.cells))
    return "\n".join(lines)


def _plain(data: bytes) -> str:
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", errors="replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def clean(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    text = re.sub(r"[ \t ]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def extract_text(name: str, data: bytes) -> tuple[str, str]:
    """Return (kind, text). Raises DocumentError with a user-facing message."""
    kind = kind_of(name)
    if len(data) > MAX_BYTES:
        raise DocumentError("The file is larger than 2 MB. Paste the list of places instead.", 413)
    if not data:
        raise DocumentError("The file is empty.")
    try:
        text = {"pdf": _pdf, "docx": _docx}.get(kind, _plain)(data)
    except DocumentError:
        raise
    except Exception:
        raise DocumentError(f"Could not read this {kind.upper()} file. Check that it opens, or paste the text.") from None
    text = clean(text)
    if not text:
        hint = " It may be a scanned image; paste the text instead." if kind == "pdf" else ""
        raise DocumentError("No readable text was found in the file." + hint)
    return kind, text[:MAX_CHARS]
