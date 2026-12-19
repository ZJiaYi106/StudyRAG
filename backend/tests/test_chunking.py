"""七种切分策略的边界、来源和检索行为。外部模型全部用本地向量替代。"""

import queue
import re
from pathlib import Path
from unittest.mock import patch

import pytest
from langchain_core.documents import Document

from app.models.search import SearchResult
from app.services import chain, embeddings, loader, ocr
from app.services.prompt import format_context
from app.services.splitter import VALID_STRATEGIES, get_splitter, split_documents


def doc(text, **meta):
    return Document(page_content=text, metadata={"document_id": "course", **meta})


@pytest.mark.parametrize("suffix", ["pdf", "docx", "md", "txt", "pptx", "xlsx"])
@pytest.mark.parametrize("strategy", sorted(VALID_STRATEGIES))
def test_sample_files_keep_content_and_provenance(suffix, strategy):
    path = Path(__file__).parent / "fixtures" / f"sample.{suffix}"
    with patch.object(ocr, "extract_images_from_pdf", return_value=[]), \
            patch.object(ocr, "ocr_page", return_value=None):
        docs = loader.load_document(str(path), "sample")
    file_type = docs[0].metadata["file_type"]
    kwargs = {"parent_size": 145, "parent_overlap": 0} if strategy == "parent_child" else {}

    def embed(lines):
        return [[1, 0] if i % 4 else [0, 1] for i in range(len(lines))]

    with patch.object(embeddings, "embed_documents", side_effect=embed):
        chunks = split_documents(docs, file_type, strategy, 60, 0, **kwargs)
    assert chunks
    for c in chunks:
        assert c.page_content.strip()
        assert c.metadata["document_id"] == "sample"
        assert c.metadata["filename"] == path.name
        if suffix in ("pdf", "pptx"):
            assert 1 <= c.metadata["page"] <= c.metadata.get("page_end", c.metadata["page"]) <= len(docs)
        elif suffix != "txt":
            assert c.metadata["chapter"]

    # 忽略排版空白。结构分块可能重复表头，但原始字符必须按原顺序完整出现。
    def compact(parts):
        return re.sub(r"\s+", "", "".join(d.page_content for d in parts))

    original, actual = compact(docs), compact(chunks)
    if strategy == "structure":
        remaining = iter(actual)
        assert all(char in remaining for char in original)
    else:
        assert actual == original


@pytest.mark.parametrize("strategy", sorted(VALID_STRATEGIES))
def test_all_strategies_keep_metadata_and_length(strategy):
    text = "课程笔记📚，注意字节边界。" * 48
    source = doc(text, page=2, filename="例子.pdf")
    with patch.object(embeddings, "embed_documents", side_effect=lambda lines: [[1, 0]] * len(lines)):
        chunks = split_documents([source], "pdf", strategy, 70, 0)
    assert len(chunks) > 1
    assert "chunk_index" not in source.metadata
    assert "".join(c.page_content for c in chunks) == text
    for i, chunk in enumerate(chunks):
        assert 0 < len(chunk.page_content) <= 70
        assert chunk.metadata["page"] == 2
        assert chunk.metadata["chunk_index"] == i
        assert chunk.metadata["chunk_strategy"] == strategy
        assert chunk.metadata["document_id"] == "course"
        assert chunk.metadata["filename"] == "例子.pdf"


def test_structure_repeats_titles_and_respects_fences():
    source = "# 第一节\n" + "概念和示例。" * 30 + "\n~~~python\n# 注释\n~~~\n## 第二节\n小结"
    assert [s[0] for s in loader.split_by_headers(source)] == ["# 第一节", "## 第二节"]
    chunks = split_documents([doc(source)], "markdown", "structure", 60, 5)
    assert all(c.page_content.startswith("# 第一节\n") for c in chunks[:-1])
    assert all(len(c.page_content) <= 60 for c in chunks)
    assert chunks[-1].metadata["chapter"] == "第二节"
    assert chunks[-1].page_content == "## 第二节\n小结"


def test_structure_preserves_sections_and_sheet_headers():
    source = "第一章 概念\n基础\n第二章 练习\n题目"
    chunks = split_documents([doc(source)], "txt", "structure")
    assert [c.metadata["chapter"] for c in chunks] == ["第一章 概念", "第二章 练习"]
    sheet = "[工作表: 一班]\n姓名 | 成绩\n"
    chunks = split_documents([doc(sheet + "甲 | 90\n" * 20)], "excel", "structure", 60, 0)
    assert len(chunks) > 1
    assert all(c.page_content.startswith(sheet) and len(c.page_content) <= 60 for c in chunks)


def test_window_stride_no_redundant_tail_and_no_cross_document():
    docs = [doc("甲" * 35, page=3), doc("乙" * 54, page=4), doc("丙", document_id="b", page=5)]
    windows = split_documents(docs, "pdf", "sliding_window", 50, 10)
    assert [c.page_content for c in windows] == ["甲" * 35 + "\n" + "乙" * 14, "乙" * 50, "丙"]
    assert [c.metadata["start_index"] for c in windows] == [0, 40, 0]
    first = SearchResult.from_chunk(windows[0], 1, "dense").to_dict()
    assert "第3–4页" in format_context([first])
    assert "page_end" not in windows[1].metadata


def test_parent_ranges_cover_only_relevant_pages_and_keep_headings():
    docs = [doc(letter * 40, page=i) for i, letter in enumerate("甲乙丙丁", 1)]
    chunks = split_documents(docs, "pdf", "parent_child", 50, 0, parent_size=100, parent_overlap=0)
    assert [(c.metadata["page"], c.metadata["page_end"]) for c in chunks] == [
        (1, 2), (1, 2), (3, 4), (3, 4),
    ]
    assert [c.metadata.get("parent_text") for c in chunks] == [
        "甲" * 40 + "\n" + "乙" * 40, None, "丙" * 40 + "\n" + "丁" * 40, None,
    ]
    parts = split_documents([doc("# 命题\n甲\n## 推论\n乙")], "markdown", "parent_child")
    assert [c.metadata["parent_index"] for c in parts] == [0, 1]


def test_semantic_batches_use_normalized_similarity_and_custom_threshold():
    sentence = "运动。"
    first = sentence * 10
    text = first + "微积分。复习。"

    def embed(lines):
        return [[1, 0] if line == sentence else [3, 4] for line in lines]

    with patch.object(embeddings, "embed_documents", side_effect=embed) as fn:
        chunks = split_documents([doc(text)], "txt", "semantic", 50, 0)
        assert [c.page_content for c in chunks] == [first, "微积分。复习。"]
        assert [len(call.args[0]) for call in fn.call_args_list] == [10, 2]
        merged = split_documents([doc(text)], "txt", "semantic", 50, 0, semantic_threshold=0.5)
        assert [c.page_content for c in merged] == [text]


@pytest.mark.parametrize("kwargs", [
    {"parent_size": 400}, {"parent_size": 600, "parent_overlap": 600},
    {"chunk_size": 100, "chunk_overlap": 100}, {"semantic_threshold": 0.1},
])
def test_validate_parent_and_child_sizes(kwargs):
    with pytest.raises(ValueError):
        get_splitter("txt", "parent_child", **kwargs)


def test_rerank_children_then_restore_unique_parents_and_keep_plain_chunks():
    candidates = [
        SearchResult("子一", .9, document_id="a", metadata={"parent_index": 0}),
        SearchResult("子二", .8, document_id="a", chunk_index=1, metadata={"parent_index": 0}),
        SearchResult("普通", .7, document_id="c"),
        SearchResult("另一份", .6, document_id="b", metadata={"parent_index": 0}),
    ]
    with patch.object(chain, "get_router") as router, \
            patch.object(chain, "get_query_rewriter") as rewrite, \
            patch.object(chain, "get_hybrid_searcher") as hybrid, \
            patch.object(chain, "get_reranker_service") as service, \
            patch.object(chain, "get_parent_texts", return_value={"a:0": "父一", "b:0": "父二"}) as parents:
        router.return_value.get_config.return_value = {"top_k": 3}
        rewrite.return_value.rewrite.return_value = ["问题"]
        hybrid.return_value.search.return_value = candidates
        rank = service.return_value.rerank
        rank.side_effect = lambda q, items, top_k: [items[i] for i in (1, 0, 2, 3)][:top_k]
        results = chain._full_search_sync("问题", 3, queue.Queue(), owner="tester")
        parents.assert_called_once_with({"a:0", "b:0"}, "tester")
        assert [c.content for c in rank.call_args.args[1]] == ["子一", "子二", "普通", "另一份"]
        assert [r["content"] for r in results] == ["父一", "普通", "父二"]
        assert results[0]["excerpt"] == "子二"
