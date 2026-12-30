import pytest

from app.services.document_processor import (
    EmptyDocumentError,
    UnsupportedDocumentError,
    extract_text,
)


def test_extract_txt() -> None:
    text, content_type = extract_text("notes.txt", b"PalmMind RAG test\nSecond line")

    assert "PalmMind RAG test" in text
    assert content_type == "text/plain"


def test_reject_unsupported_extension() -> None:
    with pytest.raises(UnsupportedDocumentError):
        extract_text("notes.docx", b"not supported")


def test_reject_empty_text() -> None:
    with pytest.raises(EmptyDocumentError):
        extract_text("empty.txt", b"  \n  ")
