import hashlib


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def stable_point_id(page_id: str, chunk_index: int) -> str:
    raw = f'{page_id}:{chunk_index}'
    return hashlib.sha1(raw.encode('utf-8')).hexdigest()
