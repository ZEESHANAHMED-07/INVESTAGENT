"""Page-aware text chunking with paragraph/sentence boundary preference."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Sequence

_PARAGRAPH_SPLIT_RE = re.compile(r"\n\s*\n+")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


@dataclass(frozen=True)
class Chunk:
    """A single text chunk anchored to one PDF page."""

    document_id: str
    page_number: int
    chunk_index: int
    text: str


def _split_long_segment(segment: str, max_len: int) -> list[str]:
    """Split a segment larger than ``max_len`` along sentences, then words."""
    if len(segment) <= max_len:
        return [segment]

    pieces: list[str] = []
    sentences = [s.strip() for s in _SENTENCE_SPLIT_RE.split(segment) if s.strip()]
    for sent in sentences:
        if len(sent) <= max_len:
            pieces.append(sent)
            continue
        words = sent.split()
        current = ""
        for word in words:
            if len(word) > max_len:
                if current:
                    pieces.append(current)
                    current = ""
                for start in range(0, len(word), max_len):
                    pieces.append(word[start : start + max_len])
            elif not current:
                current = word
            elif len(current) + 1 + len(word) <= max_len:
                current = f"{current} {word}"
            else:
                pieces.append(current)
                current = word
        if current:
            pieces.append(current)
    return pieces


def _tail_overlap(segments: list[str], overlap: int) -> list[str]:
    """Select trailing segments up to ``overlap`` characters for chunk continuity."""
    if overlap <= 0 or not segments:
        return []
    kept: list[str] = []
    total = 0
    for seg in reversed(segments):
        sep = 1 if kept else 0
        if total + sep + len(seg) <= overlap:
            kept.append(seg)
            total += sep + len(seg)
        elif not kept:
            # Take word-aligned suffix of the last segment so overlap stays <= overlap.
            suffix = seg[-overlap:]
            space = suffix.find(" ")
            if space != -1 and space + 1 < len(suffix):
                suffix = suffix[space + 1 :]
            kept.append(suffix)
            break
        else:
            break
    kept.reverse()
    return kept


def chunk_page_text(
    text: str,
    target_size: int = 900,
    overlap: int = 150,
) -> list[str]:
    """Split a single page's text into chunks without crossing page boundaries."""
    if target_size <= 0:
        raise ValueError("target_size must be positive")
    if overlap < 0 or overlap >= target_size:
        raise ValueError("overlap must be >= 0 and < target_size")

    normalized = text.replace("\r\n", "\n").strip()
    if not normalized:
        return []

    raw_paragraphs = [p.strip() for p in _PARAGRAPH_SPLIT_RE.split(normalized) if p.strip()]
    segments: list[str] = []
    for para in raw_paragraphs:
        segments.extend(_split_long_segment(para, target_size))

    chunks: list[str] = []
    current: list[str] = []
    current_len = 0

    for seg in segments:
        sep = 2 if current else 0
        if current and current_len + sep + len(seg) > target_size:
            chunks.append("\n\n".join(current))
            overlap_segs = _tail_overlap(current, overlap)
            # Ensure forward progress even if overlap + seg exceeds target_size.
            if overlap_segs and sum(len(s) for s in overlap_segs) + 2 + len(seg) <= target_size:
                current = list(overlap_segs)
                current_len = sum(len(s) for s in current) + 2 * (len(current) - 1)
            else:
                current = []
                current_len = 0
        sep = 2 if current else 0
        current.append(seg)
        current_len += sep + len(seg)

    if current:
        chunks.append("\n\n".join(current))

    return chunks


def chunk_document(
    document_id: str,
    pages: Sequence[tuple[int, str]],
    target_size: int = 900,
    overlap: int = 150,
) -> list[Chunk]:
    """Chunk an extracted document page-by-page; chunks never span pages."""
    chunks: list[Chunk] = []
    chunk_index = 0
    for page_number, page_text in pages:
        for text in chunk_page_text(page_text, target_size=target_size, overlap=overlap):
            chunks.append(
                Chunk(
                    document_id=document_id,
                    page_number=page_number,
                    chunk_index=chunk_index,
                    text=text,
                )
            )
            chunk_index += 1
    return chunks
