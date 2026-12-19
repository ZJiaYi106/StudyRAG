"""覆盖真实注册表、分批 Chroma、BM25 和异常恢复，外部嵌入用本地向量代替。"""

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from threading import Event
from unittest.mock import patch

import pytest
from fastapi import UploadFile
from fastapi.testclient import TestClient
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

from app.config import settings
from app.main import app
from app.routers import documents
from app.services import chain, loader, ocr, vectorstore
from app.services.hybrid_searcher import HybridSearcher
from app.services.retrievers.bm25_retriever import get_bm25_retriever
from app.utils import hash_store, registry
from app.utils.json_store import write_json


class LocalEmbedding(Embeddings):
    def embed_documents(self, texts):
        return [[1.0, 0.0] for _ in texts]

    def embed_query(self, text):
        return [1.0, 0.0]


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(vectorstore, "get_embeddings", LocalEmbedding)
    with TestClient(app) as http:
        yield http


def upload(client, text="代数矩阵"):
    return client.post("/api/documents", files={"file": ("课程笔记.txt", text.encode())},
                       params={"chunk_size": 100, "chunk_overlap": 0})


def test_upload_duplicate_search_and_delete(client):
    result = upload(client, "矩阵代数" * 50)
    assert result.status_code == 201
    record = result.json()
    assert upload(client, "矩阵代数" * 50).status_code == 409
    health = client.get("/api/health").json()
    assert health["document_count"] == 1
    assert health["chunk_count"] == 2
    assert len(list(Path(settings.upload_dir).iterdir())) == 1
    search = HybridSearcher()
    # 大量相同前缀的片段也要保留各自的序号。
    sources = search.search("矩阵", owner="test_user")
    assert sorted(s.chunk_index for s in sources) == [0, 1]
    assert all(s.filename == "课程笔记.txt" for s in sources)
    assert client.delete("/api/documents/" + record["id"]).status_code == 200
    assert not list(Path(settings.upload_dir).iterdir())
    assert not search.search("矩阵", owner="test_user")
    assert not hash_store._load_hashes()
    assert not registry.load_registry()
    assert not vectorstore.get_collection_stats()["count"]
    assert not get_bm25_retriever().retrieve("矩阵")


def test_batch_and_registry_failures_can_retry(client):
    text = "\n".join(f"item number {i} " + "x" * 44 for i in range(15))
    with patch.object(LocalEmbedding, "embed_documents",
                      side_effect=[[[1.0, 0.0]] * 10, RuntimeError("batch 2")]) as batches:
        assert upload(client, text).status_code == 500
    assert batches.call_count == 2
    assert vectorstore.get_collection_stats()["count"] == 0
    with patch.object(documents, "add_record", side_effect=OSError("registry")):
        assert upload(client, text).status_code == 500
    assert vectorstore.get_collection_stats()["count"] == 0
    assert not get_bm25_retriever().retrieve("item")
    assert not hash_store._load_hashes()
    assert not registry.load_registry()
    assert not list(Path(settings.upload_dir).iterdir())
    assert upload(client, text).status_code == 201
    assert vectorstore.get_collection_stats()["count"] == 15


def test_restart_recovers_interrupted_tasks(client):
    ready = upload(client, "极限").json()
    deleted = upload(client, "代数").json()
    with patch.object(documents, "remove_file", side_effect=OSError("busy")):
        assert client.delete("/api/documents/" + deleted["id"]).status_code == 500
    assert registry.get_record(deleted["id"])["state"] == "deleting"

    registry.stage_record("pending", "test_user", "pending.txt")
    path = Path(settings.upload_dir) / "pending.txt"
    path.write_text("积分")
    hash_store.mark_indexed(str(path), "积分.txt", "pending", "test_user")
    chunks = [Document(page_content="积分", metadata={"document_id": "pending"})]
    vectorstore.add_documents(chunks, owner="test_user")
    get_bm25_retriever().add_chunks(chunks)
    visible = HybridSearcher().search("积分", owner="test_user")
    assert {r.document_id for r in visible} == {ready["id"]}

    with TestClient(app) as restarted:
        assert [d["id"] for d in restarted.get("/api/documents").json()] == [ready["id"]]
    assert len(registry.load_registry()) == len(hash_store._load_hashes()) == 1
    assert vectorstore.get_collection_stats()["count"] == 1
    assert not path.exists()
    assert len(list(path.parent.iterdir())) == 1
    assert not get_bm25_retriever().retrieve("积分")
    assert len(get_bm25_retriever().retrieve("极限")) == 1


def test_register_concurrent_writes(tmp_path):
    def add(i):
        path = tmp_path / f"{i}.txt"
        path.write_text(str(i))
        registry.add_record(str(i), path.name, "txt", 1, 1)
        hash_store.mark_indexed(str(path), path.name, str(i))

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(add, range(10)))
    assert len(registry.load_registry()) == len(hash_store._load_hashes()) == 10


async def test_ingest_does_not_block_loop(monkeypatch):
    entered, release = Event(), Event()

    def write(chunks, owner):
        entered.set()
        if not release.wait(timeout=3):
            raise AssertionError("事件循环无法在写入期间执行")
        return ["id"]

    monkeypatch.setattr(documents, "add_documents", write)
    file = UploadFile(file=BytesIO(b"lecture notes"), filename="notes.txt")
    task = asyncio.create_task(documents.upload_document(file, "test_user", "recursive", 100, 0))
    try:
        assert await asyncio.to_thread(entered.wait, 2)
    finally:
        release.set()
    assert (await task).filename == "notes.txt"


def test_ocr_and_images_are_zero_based(monkeypatch):
    monkeypatch.setattr(settings, "pdf_ocr_min_chars", 100000)
    with patch.object(ocr, "ocr_page", side_effect=lambda _path, page: f"ocr-{page}"), \
            patch.object(ocr, "extract_images_from_pdf", return_value=[]) as images:
        docs = loader.load_pdf(str(Path(__file__).parent / "fixtures" / "sample.pdf"), "pdf")
    assert [(d.metadata["page"], d.page_content) for d in docs] == [(1, "ocr-0"), (2, "ocr-1")]
    assert [c.args[1] for c in images.call_args_list] == [0, 1]


def test_storage_unavailable_reports_degraded(client):
    with patch.object(vectorstore, "get_collection_stats", side_effect=OSError("offline")):
        status = client.get("/api/health").json()
    assert status["status"] == "degraded"
    assert status["chroma"] == "error"
    assert status["chunk_count"] is None


def test_cleanup_retries_when_vector_store_recovers(client):
    with patch.object(documents, "add_record", side_effect=OSError("registry")), \
            patch.object(documents, "delete_by_document_id", side_effect=OSError("offline")):
        assert upload(client).status_code == 500
    assert not list(Path(settings.upload_dir).iterdir())
    assert not hash_store._load_hashes()
    assert not get_bm25_retriever().retrieve("代数")
    assert not HybridSearcher().search("代数", owner="test_user")
    assert vectorstore.get_collection_stats()["count"] == 1
    assert upload(client).status_code == 201
    documents.recover_documents()
    assert len(registry.load_registry()) == len(hash_store._load_hashes()) == 1
    assert vectorstore.get_collection_stats()["count"] == 1


def test_unregistered_legacy_hash_does_not_prevent_retry(client, tmp_path):
    path = tmp_path / "old.txt"
    path.write_text("代数矩阵")
    hash_store.mark_indexed(str(path), path.name, "old", "test_user")
    response = upload(client)
    assert response.status_code == 201
    assert hash_store.is_duplicate(str(path), "test_user") == response.json()["id"]
    assert upload(client).status_code == 409


@pytest.mark.parametrize("matching", [True, False])
def test_legacy_filename_match_requires_correct_content(client, matching):
    record = upload(client).json()
    doc_id = record["id"]
    original = registry.get_record(doc_id)
    original.pop("state")
    path = Path(settings.upload_dir) / original.pop("stored_name")
    legacy = path.with_name("12345678123456781234567812345678.txt")
    path.rename(legacy)
    if not matching:
        legacy.write_text("不同的资料")
    write_json(registry.get_registry_path(), [original])
    store = vectorstore.get_vectorstore()
    store._collection.update(ids=store.get()["ids"], metadatas=[{"filename": legacy.name}])
    assert HybridSearcher().search("代数", owner="test_user", enable_sparse=False)[0].filename == record["filename"]
    assert client.delete("/api/documents/" + doc_id).status_code == 200
    assert legacy.exists() != matching


@pytest.mark.parametrize("endpoint", ["/api/chat", "/api/chat/stream"])
def test_question_through_real_indexes(client, endpoint):
    assert upload(client, "斑马" * 120).status_code == 201
    generator = RunnableLambda(lambda _: AIMessage(content="结论 [1]"))
    with patch.object(chain, "get_router") as router, \
            patch.object(chain, "get_query_rewriter") as rewriter, \
            patch.object(chain, "_build_llm", return_value=generator):
        router.return_value.get_config.return_value = {"top_k": 8}
        rewriter.return_value.rewrite.return_value = ["斑马"]
        response = client.post(endpoint, json={"question": "斑马", "top_k": 1})
    assert response.status_code == 200
    if endpoint.endswith("/stream"):
        data = json.loads(response.text.strip().split("\n\n")[-1].removeprefix("data: "))
        assert data["step"] == "result"
    else:
        data = response.json()
    assert data["answer"] == "结论 [1]"
    assert [s["filename"] for s in data["sources"]] == ["课程笔记.txt"]


def test_parents_survive_restart_and_cleanup(client, monkeypatch):
    text = "表格" * 50 + "斑马" * 50
    response = client.post("/api/documents", files={"file": ("教材.txt", text.encode())}, params={
        "chunk_strategy": "parent_child", "chunk_size": 50, "chunk_overlap": 0,
        "parent_size": 100, "parent_overlap": 0,
    })
    assert response.status_code == 201
    record = response.json()
    assert record["chunk_count"] == 4
    assert client.get("/api/documents").json()[0]["chunk_strategy"] == "parent_child"
    refs = {f"{record['id']}:{i}" for i in range(2)}
    assert set(vectorstore.get_parent_texts(refs, "test_user").values()) == {text[:100], text[100:]}
    assert not vectorstore.get_parent_texts(refs, "other_user")
    monkeypatch.setattr(vectorstore, "_vectorstore", None)
    get_bm25_retriever().replace_chunks([])
    with TestClient(app) as restarted:
        hits = get_bm25_retriever().retrieve("斑马", owner="test_user")
        assert [s["content"] for s in chain._select_context(hits, 2, "test_user")] == [text[100:]]
        dense = HybridSearcher().search("斑马", owner="test_user", enable_sparse=False)
        assert {s.parent_ref for s in dense} == refs
        prompts = []

        def answer(prompt):
            prompts.append(prompt.to_string())
            return AIMessage(content="答案 [1][2]")

        with patch.object(chain, "get_router") as router, \
                patch.object(chain, "get_query_rewriter") as rewriter, \
                patch.object(chain, "_build_llm", return_value=RunnableLambda(answer)):
            router.return_value.get_config.return_value = {"top_k": 2, "enable_rerank": False}
            rewriter.return_value.rewrite.return_value = ["斑马"]
            result = restarted.post("/api/chat", json={"question": "斑马"})
        assert len(result.json()["sources"]) == 2
        assert text[100:] in prompts[0] and text[:100] in prompts[0]
        assert restarted.delete("/api/documents/" + record["id"]).status_code == 200
        assert not vectorstore.get_parent_texts(refs, "test_user")
        assert not get_bm25_retriever().retrieve("斑马")


def test_semantic_ingest_retries_after_failure(client):
    params = {"chunk_strategy": "semantic", "semantic_threshold": 0.8}
    files = {"file": ("课程.txt", "课程内容。参考资料。".encode())}
    with patch("app.services.embeddings.embed_documents", side_effect=RuntimeError("service unavailable")):
        response = client.post("/api/documents", files=files, params=params)
    assert response.status_code == 500 and "Embedding" in response.json()["detail"]
    assert not registry.load_registry() and not hash_store._load_hashes()
    assert not list(Path(settings.upload_dir).iterdir())
    assert not vectorstore.get_collection_stats()["count"]
    with patch("app.services.embeddings.embed_documents", return_value=[[1, 0], [3, 4]]):
        result = client.post("/api/documents", files=files, params=params)
    assert result.status_code == 201
    assert result.json()["chunk_count"] == 2


@pytest.mark.parametrize("params, status", [
    ({"chunk_strategy": "parent_child", "parent_size": 200}, 400),
    ({"chunk_strategy": "semantic", "semantic_threshold": 1.5}, 422),
    ({"chunk_strategy": "structure", "chunk_size": 250, "chunk_overlap": 250}, 400),
    ({"chunk_strategy": "sliding_window", "parent_size": 600}, 400),
    ({"chunk_strategy": "invalid"}, 400),
])
def test_invalid_chunk_options_do_not_leave_documents(client, params, status):
    response = client.post("/api/documents", files={"file": ("notes.txt", b"course notes")}, params=params)
    assert response.status_code == status
    assert not registry.load_registry()
    assert not list(Path(settings.upload_dir).iterdir())
