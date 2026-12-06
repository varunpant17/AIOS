"""Structure- and token-aware chunkers (ROADMAP §11).

The baseline ``FixedSizeChunker`` splits on a raw character window, which can
cut sentences — and therefore meaning — in half. These chunkers respect natural
boundaries instead, so retrieved spans stay readable and self-contained.

Both implement the existing ``Chunker`` protocol and produce deterministic
``chunk_id`` values, so they are drop-in replacements.
"""

from __future__ import annotations

import hashlib
import re
from uuid import NAMESPACE_URL, uuid5

from app.rag.errors import ChunkingError
from app.rag.types import Chunk, Document

# A paragraph break is one or more blank lines.
_PARAGRAPH_SPLIT = re.compile(r"\n\s*\n+")
# Sentence end: ., ! or ? followed by whitespace. Avoids splitting on common
# abbreviations that would otherwise fragment a sentence.
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")
_ABBREVIATIONS = frozenset(
    {"e.g.", "i.e.", "etc.", "vs.", "cf.", "fig.", "no.", "dr.", "mr.", "mrs.", "st."}
)


def _chunk_id(document_id: str, position: int, text: str) -> str:
    # sha256 (not builtin hash) because str hashing is salted per process and
    # would make chunk ids non-deterministic across runs.
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
    return str(uuid5(NAMESPACE_URL, f"aios-rag:{document_id}:{position}:{digest}"))


def estimate_tokens(text: str) -> int:
    """Approximate token count without a tokenizer dependency.

    Uses the widely-used ~4-characters-per-token heuristic, floored at the word
    count so token-dense text is never underestimated. This is an estimate: swap
    in a real tokenizer (e.g. ``tiktoken``) when provider-exact budgeting matters.
    """
    if not text:
        return 0
    words = len(text.split())
    return max(words, (len(text) + 3) // 4)


def _split_sentences(text: str) -> list[str]:
    raw = _SENTENCE_SPLIT.split(text)
    sentences: list[str] = []
    for part in raw:
        piece = part.strip()
        if not piece:
            continue
        # Re-join fragments that were split on a known abbreviation.
        if sentences and sentences[-1].split()[-1].casefold() in _ABBREVIATIONS:
            sentences[-1] = f"{sentences[-1]} {piece}"
        else:
            sentences.append(piece)
    return sentences


class SentenceWindowChunker:
    """Group whole sentences into chunks that respect a token budget.

    Never splits mid-sentence. Sentences longer than the budget are emitted
    alone rather than truncated, so no content is silently dropped.
    """

    def __init__(
        self,
        max_tokens: int = 200,
        *,
        overlap_sentences: int = 1,
    ) -> None:
        if not isinstance(max_tokens, int) or isinstance(max_tokens, bool) or max_tokens < 1:
            raise ValueError("max_tokens must be a positive integer")
        if (
            not isinstance(overlap_sentences, int)
            or isinstance(overlap_sentences, bool)
            or overlap_sentences < 0
        ):
            raise ValueError("overlap_sentences must be a non-negative integer")
        self.max_tokens = max_tokens
        self.overlap_sentences = overlap_sentences

    def chunk(self, document: Document) -> list[Chunk]:
        if not isinstance(document, Document):
            raise ChunkingError("Chunker requires a validated Document.")
        sentences = _split_sentences(document.content)
        if not sentences:
            raise ChunkingError("Document content produced no non-empty chunks.")

        chunks: list[Chunk] = []
        window: list[str] = []
        tokens = 0

        def flush() -> None:
            nonlocal window, tokens
            if not window:
                return
            text = " ".join(window).strip()
            if text:
                position = len(chunks)
                chunks.append(
                    Chunk(
                        chunk_id=_chunk_id(document.document_id, position, text),
                        document_id=document.document_id,
                        text=text,
                        position=position,
                        source=document.source,
                        metadata={
                            **document.metadata,
                            "strategy": "sentence_window",
                            "estimated_tokens": estimate_tokens(text),
                        },
                    )
                )
            carry = window[-self.overlap_sentences :] if self.overlap_sentences else []
            window = list(carry)
            tokens = sum(estimate_tokens(item) for item in window)

        for sentence in sentences:
            cost = estimate_tokens(sentence)
            if window and tokens + cost > self.max_tokens:
                flush()
                # Overlap carry-over must not by itself exceed the budget.
                while window and tokens + cost > self.max_tokens:
                    window.pop(0)
                    tokens = sum(estimate_tokens(item) for item in window)
            window.append(sentence)
            tokens += cost
        flush()

        if not chunks:
            raise ChunkingError("Document content produced no non-empty chunks.")
        return chunks


class StructureAwareChunker:
    """Chunk on paragraph boundaries, subdividing oversized paragraphs.

    Preserves document structure so a retrieved chunk maps to a coherent
    section. Oversized paragraphs fall back to sentence windowing.
    """

    def __init__(self, max_tokens: int = 250) -> None:
        if not isinstance(max_tokens, int) or isinstance(max_tokens, bool) or max_tokens < 1:
            raise ValueError("max_tokens must be a positive integer")
        self.max_tokens = max_tokens
        self._fallback = SentenceWindowChunker(max_tokens, overlap_sentences=0)

    def chunk(self, document: Document) -> list[Chunk]:
        if not isinstance(document, Document):
            raise ChunkingError("Chunker requires a validated Document.")
        paragraphs = [
            block.strip()
            for block in _PARAGRAPH_SPLIT.split(document.content)
            if block.strip()
        ]
        if not paragraphs:
            raise ChunkingError("Document content produced no non-empty chunks.")

        texts: list[str] = []
        buffer: list[str] = []
        tokens = 0
        for paragraph in paragraphs:
            cost = estimate_tokens(paragraph)
            if cost > self.max_tokens:
                if buffer:
                    texts.append("\n\n".join(buffer))
                    buffer, tokens = [], 0
                # Subdivide the oversized paragraph by sentences.
                sub = Document(
                    document_id=document.document_id,
                    content=paragraph,
                    source=document.source,
                    metadata=document.metadata,
                )
                texts.extend(item.text for item in self._fallback.chunk(sub))
                continue
            if buffer and tokens + cost > self.max_tokens:
                texts.append("\n\n".join(buffer))
                buffer, tokens = [], 0
            buffer.append(paragraph)
            tokens += cost
        if buffer:
            texts.append("\n\n".join(buffer))

        cleaned = [item.strip() for item in texts if item.strip()]
        chunks = [
            Chunk(
                chunk_id=_chunk_id(document.document_id, position, text),
                document_id=document.document_id,
                text=text,
                position=position,
                source=document.source,
                metadata={
                    **document.metadata,
                    "strategy": "structure_aware",
                    "estimated_tokens": estimate_tokens(text),
                },
            )
            for position, text in enumerate(cleaned)
        ]
        if not chunks:
            raise ChunkingError("Document content produced no non-empty chunks.")
        return chunks
