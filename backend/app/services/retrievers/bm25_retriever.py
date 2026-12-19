"""内存 BM25 索引。写入时构建新版本，正在执行的查询继续读取原快照。"""

import math
from threading import Lock
from unicodedata import normalize

import jieba
from langchain_core.documents import Document
from rank_bm25 import BM25Okapi

from app.config import settings
from app.models.search import SearchResult
from app.services.interfaces import BaseRetriever

Snapshot = tuple[BM25Okapi | None, tuple[Document, ...]]

# 仅剔除功能词和提问套语。否定词、数字及技术缩写仍参与匹配。
STOP_WORDS = frozenset("""
的 是 了 和 与 或 在 对 于 将 把 及 也 而 但 从 中 有 为 用 被 到 由 来 吗 呢 啊 么 吧
这 那 一个 一种 一下 这个 那个 这些 那些 我 我们 你 其 它 它们 他 她 该 所 等 可以 能 要
什么 什么是 是什么 为何 为什么 怎么 怎样 如何 哪 哪个 哪种 哪些 哪儿 哪里 谁 多少 是否 啥
请 请问 帮我 告诉 说说 讲讲 简单 简要 详细 介绍 解释 解释一下 描述 说明 定义 简介 含义
the a an is are was were be been being to and of or that which who what when where why how
do does did can could would should please explain describe tell me about this these those it
in on by with for from at as you your i we its some
""".split())


def keywords(text: str) -> list[str]:
    return [
        word for word in jieba.cut(normalize("NFKC", text).casefold())
        if word not in STOP_WORDS and any(c.isalnum() for c in word)
    ]


class BM25Retriever(BaseRetriever):
    def __init__(self):
        self._snapshot: tuple[BM25Okapi | None, tuple[Document, ...], dict[str, Snapshot]] = (None, (), {})
        self._lock = Lock()

    def _build(self, chunks):
        # 保存独立元数据，避免调用方修改已发布的索引。纯标点片段不参与排名。
        docs, tokens = [], []
        for chunk in chunks:
            words = keywords(chunk.page_content)
            if words:
                docs.append(Document(page_content=chunk.page_content, metadata=dict(chunk.metadata)))
                tokens.append(words)
        # 文档频率、平均长度也要按账号计算，避免其他人的上传改变本账号的排名。
        groups: dict[str, list[int]] = {}
        for i, doc in enumerate(docs):
            owner = doc.metadata.get("owner")
            if owner:
                groups.setdefault(owner, []).append(i)
        combined = BM25Okapi(tokens) if tokens else None
        snapshots = {}
        for owner, indices in groups.items():
            if len(indices) == len(docs):
                snapshots[owner] = (combined, tuple(docs))
            else:
                snapshots[owner] = (
                    BM25Okapi([tokens[i] for i in indices]), tuple(docs[i] for i in indices)
                )
        self._snapshot = (combined, tuple(docs), snapshots)

    def replace_chunks(self, chunks: list[Document]) -> None:
        with self._lock:
            self._build(chunks)

    def add_chunks(self, chunks: list[Document]) -> None:
        with self._lock:
            self._build((*self._snapshot[1], *chunks))

    def remove_by_document_id(self, document_id: str) -> None:
        with self._lock:
            docs = self._snapshot[1]
            keep = [d for d in docs if d.metadata.get("document_id") != document_id]
            if len(keep) != len(docs):
                self._build(keep)

    def retrieve(
        self, query: str, top_k: int = 4, owner: str = "", document_ids: set[str] | None = None,
    ) -> list[SearchResult]:
        index, docs, snapshots = self._snapshot
        if owner:
            index, docs = snapshots.get(owner, (None, ()))
        if index is None:
            return []
        words = list(dict.fromkeys(keywords(query)))
        if not words:
            return []
        # 用原问题的 IDF 加权覆盖率做绝对过滤，不能把每组中最好的弱匹配当成强证据。
        # 未见过的专名仍计入分母。小语料中 IDF 可为负，正权重下限保留精确命中。
        unseen = math.log(2 * index.corpus_size + 1)
        weights = {w: max(1.0, index.idf.get(w, unseen)) for w in words}
        threshold = settings.sparse_min_coverage * sum(weights.values())
        scores = index.get_scores(words)
        hits = []
        for i, score in enumerate(scores):
            meta = docs[i].metadata
            if owner and meta.get("owner") != owner:
                continue
            if document_ids is not None and meta.get("document_id") not in document_ids:
                continue
            matched = sum(weight for w, weight in weights.items() if w in index.doc_freqs[i])
            if matched and matched >= threshold:
                hits.append((i, float(score)))
        if not hits:
            return []
        hits.sort(key=lambda item: item[1], reverse=True)
        high, low = hits[0][1], hits[-1][1]
        results = []
        for i, raw in hits[:top_k]:
            score = (raw - low) / (high - low) if high > low else 1.0
            results.append(SearchResult.from_chunk(docs[i], score, "sparse"))
        return results


_bm25_instance = BM25Retriever()


def get_bm25_retriever() -> BM25Retriever:
    return _bm25_instance
