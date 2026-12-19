"""用原问题、漂移的扩写、模型拒答和正常问答覆盖两种接口。"""

import hashlib
import json
import queue
from io import BytesIO
from unittest.mock import MagicMock, patch

import pytest
from langchain_core.documents import Document
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

from app.config import settings
from app.models.search import SearchResult
from app.services import chain, local_bge
from app.services.citations import answer_with_sources
from app.services.reranker import RerankerService
from app.services.retrievers.bm25_retriever import BM25Retriever, keywords


def test_stopwords_and_unseen_subject():
    index = BM25Retriever()
    index.add_chunks([
        Document(page_content="什么是框架语义？文本创作是汉语解析的一类。"),
        Document(page_content="作者提出了一种新的方法。"),
        Document(page_content="What is attention? Attention is all you need."),
    ])
    assert keywords("什么是红楼梦？") == ["红楼梦"]
    for q in ("什么是红楼梦？", "红楼梦的作者是谁？", "what is photosynthesis?", "什么是", "is it the"):
        assert not index.retrieve(q)
    assert index.retrieve("WHAT is Attention?")[0].content.startswith("What")
    assert index.retrieve("什么是框架语义？")
    index.add_chunks([Document(page_content="《红楼梦》是清代长篇小说。")])
    assert len(index.retrieve("什么是红楼梦？")) == 1


def test_expansion_only_matches_need_independent_verification():
    with patch.object(chain, "get_router") as router, patch.object(chain, "get_query_rewriter") as rewrite, \
            patch.object(chain, "get_hybrid_searcher") as hybrid, patch.object(chain, "get_reranker_service") as ranker:
        router.return_value.get_config.return_value = {"top_k": 4}
        rewrite.return_value.rewrite.return_value = ["原问题", "假设答案中的主题"]
        ranker.return_value.is_ready.return_value = False
        hybrid.return_value.search.side_effect = [[], [SearchResult("错误归因", 0.9)]]
        assert not chain._full_search_sync("原问题", None, queue.Queue(), "user")
        assert [c.kwargs["enable_sparse"] for c in hybrid.return_value.search.call_args_list] == [True, False]


def test_rerank_rejects_everything_even_with_a_long_candidate_tail(monkeypatch):
    model = RerankerService()
    model._model = MagicMock()
    model._model.predict.return_value = [0.01] * chain.RERANK_CANDIDATE_K
    monkeypatch.setattr(settings, "rerank_min_score", 0.25)
    with patch.object(chain, "get_router") as router, patch.object(chain, "get_query_rewriter") as rewrite, \
            patch.object(chain, "get_hybrid_searcher") as hybrid, patch.object(chain, "get_reranker_service", return_value=model):
        router.return_value.get_config.return_value = {"top_k": 4}
        rewrite.return_value.rewrite.return_value = ["原问题"]
        hybrid.return_value.search.return_value = [SearchResult(str(i), 0.9, document_id=str(i)) for i in range(30)]
        assert not chain._full_search_sync("原问题", None, queue.Queue(), "user")


def test_source_diversity_with_no_irrelevant_padding():
    same = [SearchResult(str(i), .93 - i / 100, document_id="one", chunk_index=i) for i in range(5)]
    other = SearchResult("另一篇", .85, document_id="two")
    selected = chain._select_context(same + [other], 4, "user")
    assert {r["document_id"] for r in selected} == {"one", "two"}
    assert len(chain._select_context(same[:2], 4, "user")) == 2
    other.score = .05
    assert all(r["document_id"] == "one" for r in chain._select_context(same + [other], 4, "user"))


@pytest.mark.parametrize("text", [
    chain.NO_EVIDENCE + "提供的参考资料均来自另一篇论文 [1][2]。",
    "**根据所提供的资料，未找到关于该问题的信息。** [1]",
    "资料不足以回答问题。[2]",
    "很抱歉，当前没有可用的相关材料。",
    "",
])
def test_refusal_has_no_sources(text):
    result = answer_with_sources(text, [{"id": 1}, {"id": 2}])
    assert result["sources"] == []
    if "[1]" in text or "[2]" in text:
        assert result["answer"] == chain.NO_EVIDENCE


def test_citations_are_valid_unique_and_renumbered():
    hits = [{"id": n} for n in range(1, 5)]
    result = answer_with_sources("结论 [3]。论据 [3, 1]。错误编号 [8]。", hits)
    assert result["answer"] == "结论 [1]。论据 [1][2]。错误编号 。"
    assert result["sources"] == [hits[2], hits[0]]
    assert answer_with_sources("没有位置编码的模型会丢失顺序信息 [2]。", hits)["sources"] == [hits[1]]
    assert not answer_with_sources("没有标注的回答", hits)["sources"]
    assert not answer_with_sources("示例 `array[2]` 和链接 [3](https://example.org)", hits)["sources"]


async def test_consistent_refusal_even_if_retrieval_has_hits():
    hits = [{"filename": "论文.pdf", "content": "论文的某个片段"}]
    refused = chain.NO_EVIDENCE + "这段话其实讲了别的问题 [1]。"
    model = RunnableLambda(lambda _: AIMessage(content=refused))
    with patch.object(chain, "_full_search_sync", return_value=hits), patch.object(chain, "_build_llm", return_value=model):
        expected = {"answer": chain.NO_EVIDENCE, "sources": []}
        assert await chain.ask("问题") == expected
        events = [json.loads(line.removeprefix("data: ")) async for line in chain.ask_stream("问题")]
        assert events[-1] == {"step": "result", **expected}
        assert all("[1]" not in event.get("content", "") for event in events)


def test_int8_download_resume_verification_and_local_reuse(tmp_path, monkeypatch):
    payload = b"model test data"
    monkeypatch.setattr(local_bge, "MODEL_DIR", tmp_path)
    monkeypatch.setattr(local_bge, "FILES", {"onnx/test.onnx": (len(payload), hashlib.sha256(payload).hexdigest())})
    monkeypatch.setattr(local_bge, "TOTAL", len(payload))
    (tmp_path / "test.onnx.part").write_bytes(payload[:4])
    response = BytesIO(payload[4:])
    response.status = 206
    response.headers = {"Content-Range": "bytes 4-14/15"}
    progress = []
    with patch.object(local_bge, "urlopen", return_value=response) as download:
        local_bge.prepare_files(lambda *event: progress.append(event))
        assert download.call_args.args[0].get_header("Range") == "bytes=4-"
        assert (tmp_path / "test.onnx").read_bytes() == payload
        assert progress[0] == ("downloading", 4, len(payload))
        assert progress[-2:] == [("verifying", 15, 15), ("loading", 15, 15)]
        local_bge.prepare_files(lambda *args: None)
        download.assert_called_once()
        (tmp_path / "test.onnx").write_bytes(b"x" * len(payload))
        with pytest.raises(ValueError, match="校验失败"):
            local_bge.prepare_files(lambda *args: None)
