import queue
from unittest.mock import MagicMock, patch

import pytest
from langchain_core.documents import Document

from app.config import settings
from app.models.search import SearchResult
from app.services import chain, reranker
from app.services.hybrid_searcher import HybridSearcher
from app.services.query_rewriter import QueryRewriter
from app.services.retrievers.bm25_retriever import BM25Retriever
from app.services.splitter import get_splitter, split_documents


def chunk(text):
    return Document(page_content=text, metadata={"document_id": text})


def test_no_keyword_match_and_threshold():
    search = HybridSearcher()
    search.bm25.add_chunks([chunk(t) for t in ("代数", "微积分", "斑马")])
    assert not search.bm25.retrieve("zebra")
    assert not search.bm25.retrieve(" ！？ ")
    search.dense.retrieve = MagicMock(return_value=[
        SearchResult(content=t, document_id=t, score=s)
        for t, s in [("斑马", 0.98), ("代数", 0.04), ("微积分", 0.01)]
    ])
    for sparse in (True, False):
        ranked = search.search("zebra", enable_sparse=sparse, enable_rerank=False)
        assert [r.content for r in ranked] == ["斑马"]


def test_bm25_delete_during_scoring_keeps_consistent_snapshot():
    index = BM25Retriever()
    index.add_chunks([chunk("apple"), chunk("pear"), chunk("orange")])
    original = index._snapshot[0]
    score = original.get_scores

    def delete_after_scoring(words):
        scores = score(words)
        index.remove_by_document_id("apple")
        return scores

    with patch.object(original, "get_scores", side_effect=delete_after_scoring):
        assert [r.content for r in index.retrieve("orange")] == ["orange"]
    assert not index.retrieve("apple")


def test_chain_deduplicates_by_chunk_and_respects_flags(monkeypatch):
    monkeypatch.setattr(settings, "hybrid_enable_sparse", False)
    monkeypatch.setattr(settings, "hybrid_enable_rerank", False)
    prefix = "课程" * 40
    first = SearchResult(prefix + "A", 0.51, document_id="a")
    other = SearchResult(prefix + "B", 0.8, document_id="b")
    better = SearchResult(prefix + "A", 0.91, document_id="a")
    with patch.object(chain, "get_router") as router, \
            patch.object(chain, "get_query_rewriter") as rewrite, \
            patch.object(chain, "get_hybrid_searcher") as hybrid, \
            patch.object(chain, "get_reranker_service") as get_ranker:
        router.return_value.get_config.return_value = {"top_k": 4}
        rewrite.return_value.rewrite.return_value = ["原问", "改写"]
        hybrid.return_value.search.side_effect = [[first, other], [better]]
        result = chain._full_search_sync("原问", None, queue.Queue())
    assert [(r["document_id"], r["score"]) for r in result] == [("a", 0.91), ("b", 0.8)]
    assert not hybrid.return_value.search.call_args.kwargs["enable_sparse"]
    get_ranker.assert_not_called()


@pytest.mark.parametrize("requested,expected", [(None, 8), (1, 1), (10, 10)])
def test_rerank_candidate_limit(requested, expected):
    with patch.object(chain, "get_router") as router, \
            patch.object(chain, "get_query_rewriter") as rewrite, \
            patch.object(chain, "get_hybrid_searcher") as hybrid, \
            patch.object(chain, "get_reranker_service") as service:
        router.return_value.get_config.return_value = {"top_k": 8}
        rewrite.return_value.rewrite.return_value = ["对比"]
        hybrid.return_value.search.return_value = [
            SearchResult(str(i), 0.8, document_id="a", chunk_index=i) for i in range(12)
        ]
        service.return_value.is_ready.return_value = True
        service.return_value.rerank.side_effect = lambda q, docs, top_k: docs[:top_k]
        assert len(chain._full_search_sync("对比", requested, queue.Queue())) == expected


def test_hyde_result_has_a_slot():
    rewriter = QueryRewriter()
    with patch.object(rewriter, "_do_rewrite", return_value=["改写一", "改写二"]), \
            patch.object(rewriter, "_do_hyde", return_value="假设答案"):
        assert rewriter.rewrite("原问") == ["原问", "改写一", "假设答案"]


def test_loading_state_reserved_before_worker_starts():
    service = reranker.RerankerService()
    with patch.object(reranker._load_executor, "submit") as submit:
        assert service.start_load("model")
        assert service.status()["loading"]
        assert not service.start_load("model")
        assert not service.unload()
        submit.assert_called_once()


def test_failed_submission_clears_loading():
    service = reranker.RerankerService()
    with patch.object(reranker._load_executor, "submit", side_effect=RuntimeError("busy")):
        with pytest.raises(RuntimeError):
            service.start_load("model")
    assert not service.status()["loading"]
    assert service.status()["error"] == "busy"


def test_character_and_token_overlap():
    chunks = split_documents([chunk("字" * 500)], "txt", "character", 100, 0)
    assert [len(c.page_content) for c in chunks] == [100] * 5
    assert get_splitter("txt", "token", 200, 0)._chunk_overlap == 0
    assert get_splitter("txt", "token", 200, 30)._chunk_overlap == 30
    for strategy in ("character", "token", "recursive"):
        with pytest.raises(ValueError, match="重叠"):
            get_splitter("txt", strategy, 100, 100)


async def test_no_evidence_does_not_generate_an_answer():
    with patch.object(chain, "_full_search_sync", return_value=[]), \
            patch.object(chain, "_build_llm") as generate:
        assert await chain.ask("问题") == {"answer": chain.NO_EVIDENCE, "sources": []}
        events = [event async for event in chain.ask_stream("问题")]
    assert chain.NO_EVIDENCE in events[-1]
    generate.assert_not_called()
