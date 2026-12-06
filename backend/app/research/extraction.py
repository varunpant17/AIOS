"""Turn uploaded files into plain text the research pipeline can index.

Supported: PDF, Word (.docx), plain text, Markdown, CSV, JSON and HTML. Every
reader works on bytes already in memory and is bounded (input size, PDF pages,
decompressed DOCX size, output length) so a hostile upload cannot exhaust the
server. Scanned/image-only PDFs have no text layer; OCR is not performed.
"""

from __future__ import annotations

import io
import zipfile
from dataclasses import dataclass
from pathlib import PurePath
from xml.etree import ElementTree

from app.research.errors import ResearchError
from app.research.tools import _TextExtractor

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_PDF_PAGES = 300
MAX_DOCX_XML_BYTES = 50 * 1024 * 1024
MAX_TEXT_CHARS = 500_000

TEXT_EXTENSIONS = frozenset({".txt", ".md", ".markdown", ".csv", ".json"})
HTML_EXTENSIONS = frozenset({".html", ".htm"})
SUPPORTED_EXTENSIONS = frozenset({".pdf", ".docx"}) | TEXT_EXTENSIONS | HTML_EXTENSIONS

_WORD_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class DocumentExtractionError(ResearchError):
    """The file is supported but its text could not be extracted."""


class UnsupportedDocumentError(DocumentExtractionError):
    """The file type is not supported."""


@dataclass(frozen=True)
class ExtractedDocument:
    title: str
    content: str
    file_type: str
    pages: int | None = None
    truncated: bool = False


def extract_document(filename: str, data: bytes) -> ExtractedDocument:
    """Extract readable text from an uploaded file's bytes."""
    path = PurePath(filename or "document")
    extension = path.suffix.lower()
    if extension not in SUPPORTED_EXTENSIONS:
        supported = ", ".join(sorted(SUPPORTED_EXTENSIONS))
        raise UnsupportedDocumentError(
            f"Unsupported file type '{extension or 'none'}'. Supported: {supported}."
        )
    if len(data) > MAX_UPLOAD_BYTES:
        raise DocumentExtractionError(
            f"File is larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB."
        )
    if not data:
        raise DocumentExtractionError("File is empty.")

    pages: int | None = None
    if extension == ".pdf":
        text, pages = _pdf_text(data)
    elif extension == ".docx":
        text = _docx_text(data)
    elif extension in HTML_EXTENSIONS:
        extractor = _TextExtractor()
        extractor.feed(_decode(data))
        text = extractor.text
    else:
        text = _decode(data)

    text = _normalize(text)
    if not text:
        hint = " It may be a scanned PDF; OCR is not supported." if extension == ".pdf" else ""
        raise DocumentExtractionError(f"No readable text was found in the file.{hint}")
    truncated = len(text) > MAX_TEXT_CHARS
    return ExtractedDocument(
        title=path.stem[:300] or "Document",
        content=text[:MAX_TEXT_CHARS],
        file_type=extension.lstrip("."),
        pages=pages,
        truncated=truncated,
    )


def _decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def _normalize(text: str) -> str:
    """Trim trailing spaces and collapse runs of blank lines."""
    lines = [line.rstrip() for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    out: list[str] = []
    for line in lines:
        if not line and out and not out[-1]:
            continue
        out.append(line)
    return "\n".join(out).strip().replace("\x00", "")


def _pdf_text(data: bytes) -> tuple[str, int]:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise DocumentExtractionError("The PDF is password protected.")
        page_count = len(reader.pages)
        if page_count > MAX_PDF_PAGES:
            raise DocumentExtractionError(
                f"The PDF has {page_count} pages; the limit is {MAX_PDF_PAGES}."
            )
        parts: list[str] = []
        total = 0
        for number, page in enumerate(reader.pages, start=1):
            page_text = (page.extract_text() or "").strip()
            if page_text:
                parts.append(f"[Page {number}]\n{page_text}")
                total += len(page_text)
            if total > MAX_TEXT_CHARS:
                break
    except DocumentExtractionError:
        raise
    except (PdfReadError, ValueError, KeyError, TypeError) as exc:
        raise DocumentExtractionError("The PDF could not be read; it may be corrupt.") from exc
    return "\n\n".join(parts), page_count


def _docx_text(data: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            try:
                info = archive.getinfo("word/document.xml")
            except KeyError as exc:
                raise DocumentExtractionError("The file is not a valid Word document.") from exc
            if info.file_size > MAX_DOCX_XML_BYTES:  # zip-bomb guard
                raise DocumentExtractionError("The Word document is too large to read.")
            xml = archive.read(info)
    except zipfile.BadZipFile as exc:
        raise DocumentExtractionError("The file is not a valid Word document.") from exc

    try:
        # Safe for untrusted input on Python 3.12+: ElementTree never resolves
        # external entities, bundled expat blocks entity-expansion bombs, and
        # the XML size is capped above.
        root = ElementTree.fromstring(xml)  # noqa: S314
    except ElementTree.ParseError as exc:
        raise DocumentExtractionError("The Word document could not be parsed.") from exc

    paragraphs: list[str] = []
    for paragraph in root.iter(f"{_WORD_NS}p"):
        pieces: list[str] = []
        for node in paragraph.iter():
            if node.tag == f"{_WORD_NS}t" and node.text:
                pieces.append(node.text)
            elif node.tag == f"{_WORD_NS}tab":
                pieces.append("\t")
            elif node.tag in (f"{_WORD_NS}br", f"{_WORD_NS}cr"):
                pieces.append("\n")
        paragraphs.append("".join(pieces))
    return "\n".join(paragraphs)
