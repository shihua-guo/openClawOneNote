from dataclasses import dataclass


@dataclass
class Chunk:
    text: str
    chunk_index: int


def split_text(text: str, chunk_size: int = 800, overlap: int = 120) -> list[Chunk]:
    text = (text or '').strip()
    if not text:
        return []

    chunks: list[Chunk] = []
    start = 0
    idx = 0
    while start < len(text):
        end = min(len(text), start + chunk_size)
        piece = text[start:end].strip()
        if piece:
            chunks.append(Chunk(text=piece, chunk_index=idx))
            idx += 1
        if end == len(text):
            break
        start = max(end - overlap, start + 1)
    return chunks
