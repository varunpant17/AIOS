import unittest

from app.rag.advanced_chunking import (
    SentenceWindowChunker,
    StructureAwareChunker,
    estimate_tokens,
)
from app.rag.embeddings import DeterministicHashEmbeddingProvider
from app.rag.errors import ChunkingError, InvalidQueryError
from app.rag.hybrid import (
    BM25Index,
    HybridVectorStore,
    LexicalOverlapReranker,
    reciprocal_rank_fusion,
    tokenize,
)
from app.rag.hybrid_retrieval import HybridRetriever
from app.rag.ingestion import IngestionService
from app.rag.types import Chunk, Document, VectorSearchResult
from app.rag.vector_store import InMemoryVectorStore


def _doc(content: str, document_id: str = "d1") -> Document:
    return Document(document_id=document_id, content=content, source="src")


def _chunk(chunk_id: str, text: str) -> Chunk:
    return Chunk(
        chunk_id=chunk_id, document_id="d1", text=text, position=0, source="src"
    )


class TokenEstimationTests(unittest.TestCase):
    def test_empty_text_is_zero_tokens(self):
        self.assertEqual(estimate_tokens(""), 0)

    def test_estimate_is_at_least_word_count(self):
        text = "one two three four five"
        self.assertGreaterEqual(estimate_tokens(text), 5)


class SentenceWindowChunkerTests(unittest.TestCase):
    def test_does_not_split_mid_sentence(self):
        content = " ".join(f"Sentence number {i} has content here." for i in range(20))
        chunks = SentenceWindowChunker(max_tokens=30).chunk(_doc(content))
        self.assertGreater(len(chunks), 1)
        for chunk in chunks:
            self.assertTrue(chunk.text.strip().endswith("."))

    def test_chunk_ids_are_deterministic_across_runs(self):
        content = "Alpha beta gamma. Delta epsilon zeta. Eta theta iota."
        first = SentenceWindowChunker(max_tokens=10).chunk(_doc(content))
        second = SentenceWindowChunker(max_tokens=10).chunk(_doc(content))
        self.assertEqual(
            [c.chunk_id for c in first], [c.chunk_id for c in second]
        )

    def test_oversized_sentence_is_emitted_not_dropped(self):
        long_sentence = " ".join(["word"] * 200) + "."
        chunks = SentenceWindowChunker(max_tokens=10).chunk(_doc(long_sentence))
        self.assertTrue(chunks)
        self.assertIn("word", chunks[0].text)

    def test_positions_are_contiguous(self):
        content = " ".join(f"Item {i} text here." for i in range(12))
        chunks = SentenceWindowChunker(max_tokens=12).chunk(_doc(content))
        self.assertEqual(
            [c.position for c in chunks], list(range(len(chunks)))
        )

    def test_rejects_invalid_configuration(self):
        with self.assertRaises(ValueError):
            SentenceWindowChunker(max_tokens=0)
        with self.assertRaises(ValueError):
            SentenceWindowChunker(max_tokens=10, overlap_sentences=-1)

    def test_blank_document_is_rejected_at_construction(self):
        # Document validation already guarantees non-blank content, so the
        # chunker can never receive it.
        with self.assertRaises(ValueError):
            _doc("   \n  ")

    def test_non_document_input_raises_chunking_error(self):
        with self.assertRaises(ChunkingError):
            SentenceWindowChunker().chunk("not a document")


class StructureAwareChunkerTests(unittest.TestCase):
    def test_respects_paragraph_boundaries(self):
        content = "First paragraph text.\n\nSecond paragraph text.\n\nThird paragraph."
        chunks = StructureAwareChunker(max_tokens=6).chunk(_doc(content))
        self.assertGreaterEqual(len(chunks), 2)

    def test_oversized_paragraph_is_subdivided(self):
        big = " ".join(f"Sentence {i} of a very long paragraph." for i in range(40))
        chunks = StructureAwareChunker(max_tokens=25).chunk(_doc(big))
        self.assertGreater(len(chunks), 1)

    def test_metadata_records_strategy(self):
        chunks = StructureAwareChunker().chunk(_doc("Only one paragraph here."))
        self.assertEqual(chunks[0].metadata["strategy"], "structure_aware")


class BM25Tests(unittest.TestCase):
    def _index(self) -> BM25Index:
        index = BM25Index()
        index.index(
            [
                _chunk("c1", "The quick brown fox jumps over the lazy dog"),
                _chunk("c2", "Vector databases support hybrid retrieval and filtering"),
                _chunk("c3", "Cooking recipes for brown bread and pastry"),
            ]
        )
        return index

    def test_ranks_exact_term_match_first(self):
        results = self._index().search("hybrid retrieval", top_k=3)
        self.assertTrue(results)
        self.assertEqual(results[0].chunk.chunk_id, "c2")

    def test_returns_empty_for_unmatched_terms(self):
        self.assertEqual(self._index().search("quantum chromodynamics", top_k=3), [])

    def test_rejects_blank_query(self):
        with self.assertRaises(InvalidQueryError):
            self._index().search("   ", top_k=3)

    def test_stopwords_are_ignored(self):
        self.assertNotIn("the", tokenize("the quick fox"))


class RRFTests(unittest.TestCase):
    def test_fuses_rankings_by_position(self):
        a = [VectorSearchResult(chunk=_chunk("x", "x text"), score=0.9)]
        b = [VectorSearchResult(chunk=_chunk("y", "y text"), score=42.0)]
        fused = reciprocal_rank_fusion([a, b], top_k=2)
        self.assertEqual({r.chunk.chunk_id for r in fused}, {"x", "y"})

    def test_item_ranked_well_in_both_lists_wins(self):
        top = _chunk("shared", "shared text")
        other = _chunk("other", "other text")
        a = [
            VectorSearchResult(chunk=top, score=0.9),
            VectorSearchResult(chunk=other, score=0.5),
        ]
        b = [
            VectorSearchResult(chunk=top, score=10.0),
            VectorSearchResult(chunk=other, score=1.0),
        ]
        fused = reciprocal_rank_fusion([a, b], top_k=2)
        self.assertEqual(fused[0].chunk.chunk_id, "shared")


class HybridRetrievalTests(unittest.TestCase):
    def _build(self):
        embeddings = DeterministicHashEmbeddingProvider(dimensions=64)
        store = HybridVectorStore(InMemoryVectorStore())
        ingestion = IngestionService(
            SentenceWindowChunker(max_tokens=40), embeddings, store
        )
        return embeddings, store, ingestion

    def test_hybrid_finds_exact_keyword_match(self):
        embeddings, store, ingestion = self._build()
        ingestion.ingest(
            _doc(
                "The error code XJ9922 indicates a disk failure. "
                "Unrelated prose about gardening and weather patterns follows here.",
                document_id="d1",
            )
        )
        retriever = HybridRetriever(embeddings, store, top_k=2)
        context = retriever.retrieve("XJ9922")
        self.assertTrue(context.retrieved_chunks)
        self.assertIn(
            "XJ9922",
            " ".join(c.chunk.text for c in context.retrieved_chunks),
        )

    def test_reranker_is_applied_and_marked(self):
        embeddings, store, ingestion = self._build()
        ingestion.ingest(
            _doc("Hybrid retrieval improves recall. Gardening is a pleasant hobby.")
        )
        retriever = HybridRetriever(
            embeddings, store, top_k=2, reranker=LexicalOverlapReranker()
        )
        context = retriever.retrieve("hybrid retrieval recall")
        self.assertTrue(context.metadata.get("reranked"))

    def test_query_text_is_cleared_after_retrieval(self):
        embeddings, store, ingestion = self._build()
        ingestion.ingest(_doc("Some indexed content about retrieval."))
        HybridRetriever(embeddings, store, top_k=1).retrieve("retrieval")
        self.assertIsNone(store._last_query)

    def test_behaves_like_plain_store_without_query_text(self):
        embeddings, store, ingestion = self._build()
        ingestion.ingest(_doc("Alpha beta gamma delta content."))
        store.set_query_text(None)
        results = store.search(embeddings.embed("alpha"), 2)
        self.assertLessEqual(len(results), 2)


class RerankerTests(unittest.TestCase):
    def test_promotes_higher_term_overlap(self):
        low = VectorSearchResult(chunk=_chunk("low", "completely unrelated text"), score=0.9)
        high = VectorSearchResult(
            chunk=_chunk("high", "hybrid retrieval recall improves"), score=0.1
        )
        ranked = LexicalOverlapReranker().rerank(
            "hybrid retrieval recall", [low, high], top_k=2
        )
        self.assertEqual(ranked[0].chunk.chunk_id, "high")

    def test_rejects_blank_query(self):
        with self.assertRaises(InvalidQueryError):
            LexicalOverlapReranker().rerank("  ", [], top_k=1)


if __name__ == "__main__":
    unittest.main()
