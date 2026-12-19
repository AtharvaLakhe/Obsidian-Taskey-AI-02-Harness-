"""Plain text from an uploaded trip document. Local only, no network."""
from __future__ import annotations

import io
import re
import zipfile
from pathlib import PurePath

MAX_BYTES = 2 * 1024 * 1024
MAX_CHARS = 20_000
MAX_PDF_PAGES = 100
MAX_DOCX_ENTRIES = 512
MAX_DOCX_EXPANDED = 16 * 1024 * 1024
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
            if not reader.decrypt(""):
                raise ValueError
        except Exception:
            raise DocumentError("This PDF is password protected. Export it without a password.") from None
    if len(reader.pages) > MAX_PDF_PAGES:
        raise DocumentError("Upload a PDF of up to 100 pages.", 413)
    parts, remaining = [], MAX_CHARS
    for page in reader.pages:
        part = (page.extract_text() or "")[:remaining]
        parts.append(part)
        remaining -= len(part) + 1
        if remaining <= 0:
            break
    return "\n".join(parts)


def _docx(data: bytes) -> str:
    import docx

    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        entries = archive.infolist()
        if (len(entries) > MAX_DOCX_ENTRIES or sum(e.file_size for e in entries) > MAX_DOCX_EXPANDED
                or any(e.flag_bits & 1 for e in entries)):
            raise DocumentError("Upload a smaller, unencrypted Word document.", 413)
    doc = docx.Document(io.BytesIO(data))
    def lines():
        for paragraph in doc.paragraphs:
            yield paragraph.text
        for table in doc.tables:
            for row in table.rows:
                yield " | ".join(cell.text.strip() for cell in row.cells)

    result = io.StringIO()
    for line in lines():
        result.write(line[:MAX_CHARS - result.tell()])
        if result.tell() >= MAX_CHARS:
            break
        result.write("\n")
    return result.getvalue()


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
