"""内存 BM25 索引。写入时构建新版本，正在执行的查询继续读取原快照。"""

from threading import Lock

import jieba
from langchain_core.documents import Document
from rank_bm25 import BM25Okapi

from app.models.search import SearchResult
from app.services.interfaces import BaseRetriever

Snapshot = tuple[BM25Okapi | None, tuple[Document, ...]]


class BM25Retriever(BaseRetriever):
    def __init__(self):
        self._snapshot: tuple[BM25Okapi | None, tuple[Document, ...], dict[str, Snapshot]] = (None, (), {})
        self._lock = Lock()

    @staticmethod
    def _tokenize(text: str) -> list[str]:
        return [word for word in jieba.cut(text.lower()) if any(c.isalnum() for c in word)]

    def _build(self, chunks):
        # 保存独立元数据，避免调用方修改已发布的索引。纯标点片段不参与排名。
        docs, tokens = [], []
        for chunk in chunks:
            words = self._tokenize(chunk.page_content)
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
        words = self._tokenize(query)
        if not words:
            return []
        scores = index.get_scores(words)
        # 小语料中命中词的 IDF 也可能为零，应检查实际词频，而非只判断分数。
        hits = [
            (i, float(score)) for i, score in enumerate(scores)
            if (not owner or docs[i].metadata.get("owner") == owner)
            and (document_ids is None or docs[i].metadata.get("document_id") in document_ids)
            and any(word in index.doc_freqs[i] for word in words)
        ]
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
