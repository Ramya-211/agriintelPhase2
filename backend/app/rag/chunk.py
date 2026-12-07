"""Structure-aware chunking: sections are never merged across headings; paragraphs are packed up to a size with a small overlap."""
import hashlib
import re
from dataclasses import dataclass

from .documents import ParsedDoc


@dataclass
class Chunk:
    index: int
    section: str | None
    page: int | None
    text: str
    content_hash: str

    @property
    def token_estimate(self) -> int:
        return max(1, len(self.text) // 4)


def _paragraphs(text: str) -> list[str]:
    return [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]


def _split_long(p: str, size: int) -> list[str]:
    if len(p) <= size:
        return [p]
    sentences, out, cur = re.split(r"(?<=[.!?])\s+", p), [], ""
    for s in sentences:
        if cur and len(cur) + len(s) + 1 > size:
            out.append(cur); cur = s
        else:
            cur = f"{cur} {s}".strip()
    if cur:
        out.append(cur)
    return [x[i:i + size] for x in out for i in range(0, len(x), size)]  # hard cap for pathological no-punctuation text


def chunk_document(doc: ParsedDoc, size: int = 1100, overlap: int = 150) -> list[Chunk]:
    if size < 200 or not 0 <= overlap < size // 2:
        raise ValueError("Invalid chunk size/overlap")
    chunks: list[Chunk] = []
    for sec in doc.sections:
        buf = ""
        pieces = [x for p in _paragraphs(sec.text) for x in _split_long(p, size)]
        def flush():
            nonlocal buf
            if buf.strip():
                txt = buf.strip()
                chunks.append(Chunk(len(chunks), sec.heading, sec.page, txt, hashlib.sha256(txt.encode()).hexdigest()))
        for p in pieces:
            if buf and len(buf) + len(p) + 2 > size:
                flush()
                tail = buf[-overlap:] if overlap else ""
                tail = tail[tail.find(" ") + 1:] if tail and " " in tail else tail   # start the overlap on a word boundary
                buf = f"{tail}\n\n{p}" if tail else p
            else:
                buf = f"{buf}\n\n{p}" if buf else p
        flush()
    # drop exact duplicate chunks (same text) within one document
    seen, unique = set(), []
    for c in chunks:
        if c.content_hash not in seen:
            seen.add(c.content_hash); c.index = len(unique); unique.append(c)
    return unique
