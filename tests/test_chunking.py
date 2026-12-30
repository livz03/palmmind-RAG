import pytest

from app.services.chunking import chunk_text, fixed_size_chunks, recursive_chunks


def test_fixed_size_chunks_cover_text_with_overlap() -> None:
    text = "The quick brown fox jumps over the lazy dog. " * 8
    chunks = fixed_size_chunks(text, chunk_size=70, overlap=15)

    assert len(chunks) > 1
    assert all(0 < len(chunk) <= 70 for chunk in chunks)
    assert chunks[0].startswith("The quick")


def test_recursive_chunks_preserve_readable_boundaries() -> None:
    text = "First paragraph has several words.\n\nSecond paragraph also has several words."
    chunks = recursive_chunks(text, chunk_size=42, overlap=8)

    assert len(chunks) >= 2
    assert all(chunk.strip() for chunk in chunks)
    assert all(len(chunk) < 70 for chunk in chunks)


def test_chunk_text_rejects_unknown_strategy() -> None:
    with pytest.raises(ValueError, match="Unsupported"):
        chunk_text("hello", "semantic", 100, 10)


def test_chunk_size_must_exceed_overlap() -> None:
    with pytest.raises(ValueError):
        fixed_size_chunks("hello world", chunk_size=10, overlap=10)
