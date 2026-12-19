"""按当前用户的已提交资料构图。仅读取现有索引，无需再次嵌入。"""

import re
import unicodedata
from collections import defaultdict
from collections.abc import Callable
from pathlib import Path
from urllib.parse import unquote

import numpy as np

from app.config import settings
from app.models.document import DocumentGraph, GraphEdge
from app.services import graph_jobs
from app.services.vectorstore import get_vectorstore
from app.utils.registry import list_records

_PAGE_SIZE = 512
_MIN_SIMILARITY = 0.70
_NEIGHBORS = 2
_LINK = re.compile(
    r"\[\[([^\[\]\n|]+)(?:\|[^\]\n]*)?\]\]"
    r"|\[[^\[\]\n]*\]\(\s*(?:<([^>\n]+)>|([^\s)]+))(?:\s+['\"][^)\n]*['\"])?\s*\)"
)


def _key(name: str) -> str:
    return unicodedata.normalize("NFKC", Path(name).name).strip().casefold()


def _references(records: list[dict]):
    """从原始文本读链接，分块边界不影响解析。链接只用来查找同账号文件名。"""
    names = defaultdict(set)
    for record in records:
        name = _key(record["filename"])
        names[name].add(record["id"])
        names[Path(name).stem].add(record["id"])

    for record in records:
        if record["file_type"] not in {"markdown", "txt"}:
            continue
        stored = record.get("stored_name") or ""
        if Path(stored).name != stored or Path(stored).stem != record["id"]:
            continue
        path = Path(settings.upload_dir) / stored
        try:
            with path.open(encoding="utf-8") as fp:
                for line in fp:
                    for match in _LINK.finditer(line):
                        link = next(part for part in match.groups() if part is not None)
                        target = unquote(re.split(r"[?#]", link, 1)[0]).strip().replace("\\", "/")
                        if not target or ":" in target or target.startswith("//"):
                            continue
                        ids = names.get(_key(target))
                        if ids and len(ids) == 1 and record["id"] not in ids:
                            yield record["id"], next(iter(ids))
        except (OSError, UnicodeError):
            # 老资料可能只保留向量索引，仍可展示相似关系。
            continue


def _centroids(owner: str, ready: set[str], collect: Callable | None = None) -> dict[str, np.ndarray]:
    store = get_vectorstore()
    sums = {}
    offset = 0
    where = {"owner": owner}
    include = ["metadatas", "embeddings"]
    if collect:
        where = {"$and": [where, {"document_id": {"$in": sorted(ready)}}]}
        include.append("documents")
    while True:
        page = store.get(where=where, limit=_PAGE_SIZE, offset=offset, include=include)
        metadata = page["metadatas"] or []
        if not metadata:
            break
        for index, (meta, vector) in enumerate(zip(metadata, page["embeddings"])):
            if not meta or meta.get("owner") != owner or meta.get("document_id") not in ready:
                continue
            doc_id = meta["document_id"]
            if collect:
                collect(doc_id, meta, page["documents"][index] or "")
            vector = np.asarray(vector, dtype=np.float32)
            norm = np.linalg.norm(vector)
            if norm > 0 and np.isfinite(norm):
                if doc_id not in sums:
                    sums[doc_id] = np.zeros_like(vector)
                sums[doc_id] += vector / norm
        offset += len(metadata)
        if len(metadata) < _PAGE_SIZE:
            break
    return {key: row / norm for key, row in sums.items() if (norm := np.linalg.norm(row)) > 0}


def _similarities(centroids: dict[str, np.ndarray]):
    if len(centroids) < 2:
        return
    ids = sorted(centroids)
    matrix = np.stack([centroids[doc_id] for doc_id in ids])
    # 分批计算余弦相似度，避免为整个资料库保存 N × N 的矩阵。
    for start in range(0, len(ids), 128):
        scores = matrix[start:start + 128] @ matrix.T
        for i, row in enumerate(scores, start):
            row[i] = -1
            for _ in range(_NEIGHBORS):
                j = int(row.argmax())
                if row[j] < _MIN_SIMILARITY:
                    break
                yield ids[i], ids[j], round(min(1.0, float(row[j])), 4)
                row[j] = -1


def document_edges(records: list[dict], centroids: dict[str, np.ndarray]) -> list[GraphEdge]:
    # 同一对文件只画一条线，手动链接优先于内容相似。
    edges = {}
    for source, target in _references(records):
        key = frozenset((source, target))
        edges.setdefault(key, GraphEdge(source=source, target=target, kind="reference"))
    for source, target, score in _similarities(centroids):
        key = frozenset((source, target))
        edges.setdefault(key, GraphEdge(source=source, target=target, kind="semantic", score=score))
    return list(edges.values())


def build_document_graph(owner: str) -> DocumentGraph:
    records = list_records(owner=owner) if owner else []
    nodes = graph_jobs.library_items(records, graph_jobs.snapshot(owner, records, labels=False))
    edges = document_edges(records, _centroids(owner, {n.id for n in nodes})) if len(nodes) > 1 else []
    return DocumentGraph(nodes=nodes, edges=edges)
