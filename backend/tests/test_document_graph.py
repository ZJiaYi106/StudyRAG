"""用临时注册表与真实 Chroma 验证图谱，嵌入过程离线。"""

from concurrent.futures import ThreadPoolExecutor
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest
from fastapi.testclient import TestClient
from langchain_core.embeddings import Embeddings

from app.main import app
from app.config import settings
from app.services import document_graph, graph_extraction, graph_jobs, knowledge_graph, vectorstore
from app.utils import registry
from app.utils.auth import get_current_user


class OfflineEmbedding(Embeddings):
    def embed_documents(self, texts):
        return [[0.0, 1.0] if "植物" in text else [1.0, 0.0] for text in texts]

    def embed_query(self, text):
        raise AssertionError("构图不应调用嵌入模型")


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(vectorstore, "get_embeddings", OfflineEmbedding)
    monkeypatch.setattr(document_graph, "_PAGE_SIZE", 2)
    with TestClient(app) as http:
        yield http


def upload(client, filename, text):
    response = client.post("/api/documents", files={"file": (filename, text.encode())})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def graph(client):
    response = client.get("/api/documents/graph")
    assert response.status_code == 200, response.text
    return response.json()


def test_graph_tracks_upload_delete_and_isolated_nodes(client):
    assert graph(client) == {"nodes": [], "edges": []}
    a = upload(client, "甲.txt", "向量检索")
    assert graph(client)["edges"] == []
    b = upload(client, "乙.txt", "向量数据库")
    c = upload(client, "丙.txt", "植物学")
    data = graph(client)
    assert data["nodes"] == client.get("/api/documents").json()
    edge, = data["edges"]
    assert {edge["source"], edge["target"]} == {a, b}
    assert edge["kind"] == "semantic" and edge["score"] == 1
    assert client.delete(f"/api/documents/{b}").status_code == 200
    data = graph(client)
    assert {n["id"] for n in data["nodes"]} == {a, c}
    assert data["edges"] == []


def test_manual_links_win_and_resolve_when_target_arrives(client):
    a = upload(client, "一.md", "[[一]] [[子目录/二#标题|链接]] [[二.txt]]\n"
               "[笔记](./My%20File.md) [再看](<My File.md#topic>)\n"
               "[外链](https://example.org/三.txt) [本节](#三.txt)")
    assert graph(client)["edges"] == []
    b = upload(client, "二.txt", "向量检索")
    c = upload(client, "My File.md", "植物学笔记")
    upload(client, "三.txt", "植物分类")
    edges = graph(client)["edges"]
    references = [(e["source"], e["target"]) for e in edges if e["kind"] == "reference"]
    assert sorted(references) == sorted([(a, b), (a, c)])
    assert len(edges) == 3
    upload(client, "二.txt", "同名的另一篇")
    assert [e["target"] for e in graph(client)["edges"] if e["kind"] == "reference"] == [c]


def test_owner_and_ready_state_scope_nodes_links_and_vectors(client, monkeypatch):
    a = upload(client, "甲.txt", "[[其他用户]] [[未就绪]]")
    b = upload(client, "乙.txt", "植物")
    c = upload(client, "未就绪.txt", "数学")
    registry.mark_deleting(registry.get_record(c))
    with monkeypatch.context() as other:
        other.setitem(app.dependency_overrides, get_current_user, lambda: "bob")
        upload(client, "其他用户.txt", "[[甲]]")
        assert len(graph(client)["nodes"]) == 1
    data = graph(client)
    assert {n["id"] for n in data["nodes"]} == {a, b}
    assert data["edges"] == []
    assert not ({"owner", "stored_name", "embeddings", "content"} & data["nodes"][0].keys())
    monkeypatch.delitem(app.dependency_overrides, get_current_user)
    assert client.get("/api/documents/graph").status_code in (401, 403)


def test_nearest_neighbors_are_bounded_and_ignore_zero_vectors(monkeypatch):
    vectors = {str(i): np.array([1.0, 0]) for i in range(150)}
    edges = list(document_graph._similarities(vectors))
    assert len(edges) == len(vectors) * 2
    assert all(a != b and score == 1 for a, b, score in edges)

    class Store:
        def get(self, where, **kwargs):
            assert where == {"owner": "alice"}
            return {"metadatas": [{"document_id": "a", "owner": "alice"},
                                  {"document_id": "b", "owner": "bob"}],
                    "embeddings": [[0.0, 0], [1.0, 0]]}

    monkeypatch.setattr(document_graph, "get_vectorstore", Store)
    assert document_graph._centroids("alice", {"a", "b"}) == {}


def test_knowledge_tracks_concepts_and_incremental_updates(client, monkeypatch):
    url = "/api/documents/graph/knowledge"
    assert client.get(url).json() == {"nodes": [], "edges": [], "entries": [], "sections": []}
    profile = Mock(wraps=knowledge_graph._profile)
    monkeypatch.setattr(knowledge_graph, "_profile", profile)
    a = upload(client, "自注意力.md", "# 第一个算例\n自注意力将 Transformer 的输入拆成多个表示。")
    first = client.get(url).json()
    assert profile.call_count == 1
    assert first["sections"][0]["location"] == "第一个算例"
    assert "注意力机制" in {e["label"] for e in first["entries"]}
    assert client.get(url).json() == first
    assert profile.call_count == 1
    b = upload(client, "嵌入笔记.txt", "Transformer 和 BERT 的编码器与句向量。")
    data = client.get(url).json()
    assert profile.call_count == 2
    concept = next(e for e in data["entries"] if e["label"] == "Transformer")
    assert {s["document_id"] for s in concept["sources"]} == {a, b}
    assert all("Transformer" in s["excerpt"] for s in concept["sources"])
    assert client.delete("/api/documents/" + a).status_code == 200
    remaining = client.get(url).text
    assert a not in remaining and "第一个算例" not in remaining and "注意力机制" not in remaining
    assert profile.call_count == 2


def test_graph_original_and_explanation_scope(client, monkeypatch):
    from app.routers import documents

    model = Mock()
    model.return_value.invoke.return_value.content = "基于摘录生成的解读"
    monkeypatch.setattr(documents, "ChatOpenAI", model)
    content = "自注意力权重与位置编码。"
    a = upload(client, "读懂自注意力.txt", content)
    original = f"/api/documents/{a}/original"
    explain = "/api/documents/graph/explain"
    query = {"entry_id": "concept:自注意力"}
    assert client.get(original).content.decode() == content
    assert "attachment" in client.get(original).headers["content-disposition"]
    with monkeypatch.context() as other:
        other.setitem(app.dependency_overrides, get_current_user, lambda: "other")
        upload(client, "其他账号.txt", "私有内容不得出现")
        assert content not in client.get("/api/documents/graph/knowledge").text
        assert client.get(original).status_code == 404
        assert client.post(explain, json=query).status_code == 404
    model.assert_not_called()
    assert client.post(explain, json=query).json() == {"text": "基于摘录生成的解读"}
    messages = model.return_value.invoke.call_args.args[0]
    assert content in messages[-1][1] and "私有内容" not in messages[-1][1]
    model.return_value.invoke.side_effect = RuntimeError("provider details")
    assert client.post(explain, json=query).status_code == 502
    assert client.delete("/api/documents/" + a).status_code == 200
    assert client.get(original).status_code == 404
    assert client.post(explain, json=query).status_code == 404


def test_topic_excerpts_prefer_abstract_to_front_matter():
    from app.models.document import DocumentListItem
    from app.services.knowledge_graph import _profile

    doc = DocumentListItem(id="d", filename="Attention.pdf", file_type="pdf", chunk_count=3,
                           created_at="2026-12-01T00:00:00")
    chunks = [(0, "第 1 页", "Copyright. All rights reserved. Transformer paper."),
              (1, "第 1 页", "Authors. Abstract We describe the Transformer architecture for machine translation "
                             "using multi-head self-attention instead of recurrence."),
              (2, "第 2 页", "Self-attention is used. A separate page.")]
    profile = _profile(doc, chunks, None)
    assert profile.sections[0].excerpt.startswith("We describe")
    assert "Copyright" not in profile.terms["Transformer"].excerpt
    assert profile.sections[1].location == "第 2 页"


KNOWLEDGE = "/api/documents/graph/knowledge"
FILL = "/api/documents/graph/extract"
TEXT = "授粉昆虫采集花粉时促进传粉。"
REPLY = SimpleNamespace(content='{"topic":["植物繁殖","传粉"],"concepts":'
                                '[["昆虫传粉","授粉昆虫"],["无效项","月球"],["花粉","花粉"]]}')


@pytest.fixture
def extraction(monkeypatch, tmp_path):
    assert graph_jobs._path().parent == tmp_path
    monkeypatch.setattr(settings, "graph_extraction_enabled", True)
    monkeypatch.setattr(settings, "llm_model", "deepseek-v4.1-flash")
    model = Mock()
    model.return_value.invoke.return_value = REPLY
    monkeypatch.setattr(graph_extraction, "ChatOpenAI", model)
    with ThreadPoolExecutor(max_workers=3) as pool:
        submitted = []
        def submit(*args):
            job = pool.submit(*args)
            submitted.append(job)
            return job

        monkeypatch.setattr(graph_jobs, "_pool", SimpleNamespace(submit=submit))
        yield model, submitted


def test_upload_enqueues_once_without_blocking_and_refreshes_profile(client, extraction):
    model, jobs = extraction
    arrived, release = Event(), Event()

    def generate(*args, **kwargs):
        arrived.set()
        assert release.wait(5)
        return REPLY

    model.return_value.invoke.side_effect = generate
    try:
        doc_id = upload(client, "植物.txt", TEXT)
        assert arrived.wait(3)
        assert client.get(KNOWLEDGE).json()["nodes"][0]["graph_status"] == "pending"
        assert client.post(FILL).json() == {"queued": 0}
        assert graph_jobs.enqueue("test_user", doc_id) is None
        assert client.post("/api/documents", files={"file": ("副本.txt", TEXT.encode())}).status_code == 409
    finally:
        release.set()
    jobs[0].result(timeout=3)
    assert model.call_args.kwargs["model"] == "deepseek-v4.1-flash"
    assert model.call_args.kwargs["max_retries"] == 0
    assert TEXT in model.return_value.invoke.call_args.args[0][1][1]
    data = client.get(KNOWLEDGE).json()
    assert data["nodes"] == client.get("/api/documents").json()
    assert data["nodes"][0]["graph_status"] == "ready"
    assert {e["label"] for e in data["entries"]} == {"植物繁殖", "昆虫传粉", "花粉"}
    assert all(e["sources"][0]["document_id"] == doc_id for e in data["entries"])
    knowledge_graph._cache.clear()
    graph_jobs.resume_pending()
    assert client.get(KNOWLEDGE).json() == data
    assert client.post(FILL).json() == {"queued": 0}
    assert model.return_value.invoke.call_count == 1


def test_same_bytes_after_delete_reuse_labels_with_new_sources_but_not_across_accounts(client, extraction, monkeypatch):
    model, jobs = extraction
    a = upload(client, "原始.txt", TEXT)
    jobs[0].result(timeout=3)
    assert client.delete("/api/documents/" + a).status_code == 200
    assert client.get(KNOWLEDGE).json()["entries"] == []
    b = upload(client, "改名.md", TEXT)
    assert b != a and len(jobs) == 1
    data = client.get(KNOWLEDGE).json()
    assert data["nodes"][0]["graph_status"] == "ready"
    assert data["entries"] and all(e["sources"][0]["document_id"] == b for e in data["entries"])
    with monkeypatch.context() as other:
        other.setitem(app.dependency_overrides, get_current_user, lambda: "other")
        assert graph_jobs.enqueue("other", b) is None
        assert client.get(KNOWLEDGE).json()["entries"] == []
        c = upload(client, "改名.md", TEXT)
        jobs[-1].result(timeout=3)
        assert {s["document_id"] for e in client.get(KNOWLEDGE).json()["entries"] for s in e["sources"]} == {c}
    assert model.return_value.invoke.call_count == 2


def test_timeout_requires_explicit_retry_and_never_reextracts_success(client, extraction):
    model, jobs = extraction
    model.return_value.invoke.side_effect = TimeoutError("gateway")
    doc = upload(client, "授粉.txt", TEXT)
    jobs[0].result(timeout=3)
    assert client.get(KNOWLEDGE).json()["nodes"][0]["graph_status"] == "failed"
    graph_jobs.resume_pending()
    assert graph_jobs.enqueue("test_user", doc) is None
    assert model.return_value.invoke.call_count == 1
    model.return_value.invoke.side_effect = None
    assert client.post(FILL).json() == {"queued": 1}
    jobs[-1].result(timeout=3)
    assert client.get(KNOWLEDGE).json()["nodes"][0]["graph_status"] == "ready"
    assert client.post(FILL).json() == {"queued": 0}
    assert model.return_value.invoke.call_count == 2


def test_queued_work_survives_restart_competing_workers_and_deletion(client, extraction, monkeypatch):
    model, jobs = extraction
    with monkeypatch.context() as paused:
        paused.setattr(graph_jobs, "_pool", Mock())
        a = upload(client, "课件.txt", TEXT)
        b = upload(client, "临时.txt", "不应发送")
        assert client.delete("/api/documents/" + b).status_code == 200
    graph_jobs.resume_pending()
    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(lambda _: graph_jobs.enqueue("test_user", a), range(12)))
    for job in jobs:
        job.result(timeout=3)
    assert model.return_value.invoke.call_count == 1
    assert "不应发送" not in str(model.return_value.invoke.call_args)
    assert client.get(KNOWLEDGE).json()["nodes"][0]["graph_status"] == "ready"


def test_offline_import_has_no_remote_side_effect_on_read_or_startup(client, extraction, monkeypatch):
    model, jobs = extraction
    with monkeypatch.context() as offline:
        offline.setattr(settings, "graph_extraction_enabled", False)
        upload(client, "植物.txt", TEXT)
        assert client.post(FILL).status_code == 503
    graph_jobs.resume_pending()
    assert client.get(KNOWLEDGE).json()["nodes"][0]["graph_status"] == "local"
    assert not jobs and not model.called
    assert client.post(FILL).json() == {"queued": 1}
    jobs[0].result(timeout=3)
    assert client.get(KNOWLEDGE).json()["nodes"][0]["graph_status"] == "ready"


def test_sampling_is_bounded_and_filters_by_owner_and_document(monkeypatch):
    store = Mock()
    store.get.return_value = {
        "metadatas": [{"owner": owner, "document_id": doc, "chunk_index": idx} for owner, doc, idx in
                      [("alice", "a", 1), ("bob", "a", 0), ("alice", "b", 0), ("alice", "a", 0)]],
        "documents": ["X" * 2000, "别人", "其他文件", "第一段"],
    }
    monkeypatch.setattr(graph_extraction, "get_vectorstore", lambda: store)
    parts = graph_extraction.sample({"owner": "alice", "id": "a", "chunk_count": 10000})
    assert parts == ["第一段", "X" * 550]
    assert len(graph_extraction.sample_indices(10000)) == 16
    assert graph_extraction.find_anchor("观 察植物", "观察") == 0
    with pytest.raises(ValueError):
        graph_extraction.parse_result('{"topic":["科幻","月球"],"concepts":[]}', parts)
