from collections.abc import Sequence


def fixed_size_chunks(text: str, chunk_size: int, overlap: int) -> list[str]:
    """Split text into roughly equal character windows with a configurable overlap."""
    clean_text = text.strip()
    if not clean_text:
        return []
    if chunk_size <= 0 or overlap < 0 or overlap >= chunk_size:
        raise ValueError("chunk_size must be positive and overlap must be smaller than chunk_size")

    chunks: list[str] = []
    start = 0
    text_length = len(clean_text)

    while start < text_length:
        end = min(start + chunk_size, text_length)
        if end < text_length:
            # Avoid cutting in the middle of a word when a nearby boundary exists.
            boundary = clean_text.rfind(" ", start + int(chunk_size * 0.7), end)
            if boundary > start:
                end = boundary
        chunk = clean_text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= text_length:
            break
        start = max(end - overlap, start + 1)

    return chunks


def _split_recursively(text: str, chunk_size: int, separators: Sequence[str]) -> list[str]:
    if len(text) <= chunk_size:
        return [text] if text.strip() else []

    separator = next((item for item in separators if item and item in text), None)
    if separator is None:
        return [text[index : index + chunk_size] for index in range(0, len(text), chunk_size)]

    pieces = text.split(separator)
    atomic_parts = [piece + separator for piece in pieces[:-1]] + [pieces[-1]]
    result: list[str] = []
    for part in atomic_parts:
        if not part.strip():
            continue
        if len(part) > chunk_size:
            next_separators = separators[separators.index(separator) + 1 :]
            result.extend(_split_recursively(part, chunk_size, next_separators))
        else:
            result.append(part)
    return result


def recursive_chunks(text: str, chunk_size: int, overlap: int) -> list[str]:
    """Split on paragraph/sentence/word boundaries, then merge pieces with overlap."""
    clean_text = text.strip()
    if not clean_text:
        return []
    if chunk_size <= 0 or overlap < 0 or overlap >= chunk_size:
        raise ValueError("chunk_size must be positive and overlap must be smaller than chunk_size")

    separators = ("\n\n", "\n", ". ", "? ", "! ", "; ", ", ", " ")
    parts = _split_recursively(clean_text, chunk_size, separators)

    chunks: list[str] = []
    current = ""
    for part in parts:
        candidate = f"{current}{part}" if current else part
        if len(candidate) <= chunk_size:
            current = candidate
            continue

        if current.strip():
            chunks.append(current.strip())
        tail = current[-overlap:] if overlap else ""
        current = f"{tail}{part}"
        if len(current) > chunk_size:
            # Handles a large unsplittable segment safely.
            chunks.extend(fixed_size_chunks(current, chunk_size, overlap))
            current = ""

    if current.strip():
        chunks.append(current.strip())
    return chunks


def chunk_text(text: str, strategy: str, chunk_size: int, overlap: int) -> list[str]:
    if strategy == "fixed_size":
        return fixed_size_chunks(text, chunk_size, overlap)
    if strategy == "recursive":
        return recursive_chunks(text, chunk_size, overlap)
    raise ValueError(f"Unsupported chunking strategy: {strategy}")
