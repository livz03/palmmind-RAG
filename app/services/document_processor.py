from io import BytesIO
from pathlib import Path

from pypdf import PdfReader


class UnsupportedDocumentError(ValueError):
    """Raised when an uploaded file type is not supported."""


class EmptyDocumentError(ValueError):
    """Raised when no usable text can be extracted from a document."""


def extract_text(filename: str, content: bytes) -> tuple[str, str]:
    extension = Path(filename).suffix.lower()

    if extension == ".txt":
        text = content.decode("utf-8-sig", errors="replace")
        content_type = "text/plain"
    elif extension == ".pdf":
        reader = PdfReader(BytesIO(content))
        page_text: list[str] = []
        for page_number, page in enumerate(reader.pages, start=1):
            extracted = page.extract_text() or ""
            if extracted.strip():
                page_text.append(f"[Page {page_number}]\n{extracted}")
        text = "\n\n".join(page_text)
        content_type = "application/pdf"
    else:
        raise UnsupportedDocumentError("Only .pdf and .txt files are accepted.")

    normalized = "\n".join(line.rstrip() for line in text.splitlines()).strip()
    if not normalized:
        raise EmptyDocumentError(
            "No extractable text was found. Scanned PDFs need OCR before they can be ingested."
        )
    return normalized, content_type
