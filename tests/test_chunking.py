import pytest

from app.services.chunking import (
    chunk_text,
    fixed_size_chunks,
    recursive_chunks,
)


def test_fixed_size_chunks_cover_text_with_overlap() -> None:
    text = "The quick brown fox jumps over the lazy dog. " * 8

    chunks = fixed_size_chunks(
        text=text,
        chunk_size=70,
        overlap=15,
    )

    assert len(chunks) > 1
    assert all(0 < len(chunk) <= 70 for chunk in chunks)
    assert chunks[0].startswith("The quick")

    for index in range(len(chunks) - 1):
        left_words = set(chunks[index].split())
        right_words = set(chunks[index + 1].split())

        assert left_words.intersection(right_words)


def test_recursive_chunks_preserve_readable_boundaries() -> None:
    text = "First paragraph has several words.\n\nSecond paragraph also has several words."

    chunks = recursive_chunks(
        text=text,
        chunk_size=42,
        overlap=8,
    )

    assert len(chunks) >= 2
    assert all(chunk.strip() for chunk in chunks)
    assert all(len(chunk) <= 42 for chunk in chunks)


def test_recursive_chunks_preserve_overlap() -> None:
    text = " ".join(f"unique_word_{index:04d}" for index in range(200))

    chunks = recursive_chunks(
        text=text,
        chunk_size=100,
        overlap=20,
    )

    assert len(chunks) > 1
    assert all(len(chunk) <= 100 for chunk in chunks)

    for index in range(len(chunks) - 1):
        left_words = set(chunks[index].split())
        right_words = set(chunks[index + 1].split())

        assert left_words.intersection(right_words)


def test_empty_text_returns_no_chunks() -> None:
    assert fixed_size_chunks("", 100, 10) == []
    assert fixed_size_chunks("   ", 100, 10) == []
    assert recursive_chunks("", 100, 10) == []
    assert recursive_chunks("   ", 100, 10) == []


def test_chunk_text_rejects_unknown_strategy() -> None:
    with pytest.raises(ValueError, match="Unsupported"):
        chunk_text("hello", "semantic", 100, 10)


@pytest.mark.parametrize(
    ("chunk_size", "overlap"),
    [
        (0, 0),
        (-1, 0),
        (10, -1),
        (10, 10),
        (10, 11),
    ],
)
def test_invalid_chunk_configuration_is_rejected(
    chunk_size: int,
    overlap: int,
) -> None:
    with pytest.raises(ValueError):
        fixed_size_chunks("hello world", chunk_size, overlap)

    with pytest.raises(ValueError):
        recursive_chunks("hello world", chunk_size, overlap)
