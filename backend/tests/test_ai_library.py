"""资料清单、离线向量、去重和账号间的检索隔离。"""

import hashlib
import json
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings

import import_ai_library as library
from app.config import settings
from app.main import app
from app.services import embeddings, vectorstore
from app.services.retrievers.bm25_retriever import BM25Retriever, get_bm25_retriever
from app.utils import user_store
from app.utils.auth import get_current_user


def test_public_library_files():
    catalog = json.loads((library.LIBRARY / "catalog.json").read_text(encoding="utf-8"))
    assert any(item.get("download") == "https://arxiv.org/pdf/1706.03762v7" for item in catalog)
    for entry in catalog:
        path = library.LIBRARY / entry["path"]
        if entry["distribution"] != "source-only" or path.exists():
            library.verify(path, entry["bytes"], entry["sha256"])


def test_wrong_digest_does_not_replace_original(tmp_path):
    path = tmp_path / "original.pdf"
    path.write_bytes(b"local")
    with pytest.raises(ValueError):
        library.ensure_file(path, 5, hashlib.sha256(b"other").hexdigest(), "https://arxiv.org/pdf/1706.03762v7")
    assert path.read_bytes() == b"local"


def test_local_model_selection(monkeypatch):
    monkeypatch.setattr(settings, "embedding_model", library.LOCAL_MODEL)
    monkeypatch.setattr(embeddings, "_embeddings", None)
    with patch("app.services.local_minilm.LocalMiniLM") as model, patch.object(embeddings, "OpenAIEmbeddings") as cloud:
        assert embeddings.get_embeddings() is embeddings.get_embeddings() is model.return_value
        model.assert_called_once()
        cloud.assert_not_called()


def test_ranking_independent_of_other_corpora():
    index = BM25Retriever()
    def doc(text, user):
        return Document(page_content=text, metadata={"owner": user, "document_id": text})
    index.add_chunks([doc(text, "admin") for text in ["cat cat", "cat dog", "dog", "fox", "bird"]])
    def results():
        return [(hit.content, hit.score) for hit in index.retrieve("cat dog", owner="admin")]
    before = results()
    index.add_chunks([doc("cat " * i, "student") for i in range(1, 16)])
    assert before and results() == before
    assert not index.retrieve("dog", owner="student")


class OfflineEmbedding(Embeddings):
    def embed_documents(self, texts):
        return [[1.0, 0.0] for _ in texts]

    def embed_query(self, text):
        return [1.0, 0.0]


@pytest.mark.asyncio
async def test_admin_restore_and_other_account(monkeypatch, tmp_path):
    # 使用独立用户文件和临时向量库，通过正常注册流程建立两个测试账号。
    monkeypatch.setattr(user_store, "get_user_store_path", lambda: str(tmp_path / "users.json"))
    monkeypatch.setattr(vectorstore, "get_embeddings", OfflineEmbedding)
    monkeypatch.delitem(app.dependency_overrides, get_current_user, raising=False)
    path = tmp_path / "lesson.md"
    path.write_text("# Attention\nMulti-head attention", encoding="utf-8")
    with TestClient(app) as http:
        with pytest.raises(ValueError):
            library.require_admin()
        def register(name):
            response = http.post("/api/auth/register", json={"username": name, "password": "fixture-only"})
            assert response.status_code == 201
            return {"Authorization": "Bearer " + response.json()["access_token"]}
        admin = register("admin")
        other = register("student")
        library.require_admin()
        await library.restore([path])
        await library.restore([path])
        records = http.get("/api/documents", headers=admin).json()
        assert len(records) == 1
        assert http.get("/api/documents", headers=other).json() == []
        assert http.delete("/api/documents/" + records[0]["id"], headers=other).status_code == 403
        assert http.post("/api/chat", headers=other, json={"question": "attention"}).status_code == 400
        assert not get_bm25_retriever().retrieve("attention", owner="student")
        assert not vectorstore.similarity_search("attention", owner="student")
        assert get_bm25_retriever().retrieve("attention", owner="admin")
        assert vectorstore.similarity_search("attention", owner="admin")
        # 另一账号可以上传相同原文，记录和检索命中仍按所有者独立。
        own = http.post("/api/documents", headers=other, files={"file": (path.name, path.read_bytes())})
        assert own.status_code == 201 and own.json()["id"] != records[0]["id"]
        assert {r.document_id for r in get_bm25_retriever().retrieve("attention", owner="student")} == {own.json()["id"]}
        assert {doc.metadata["document_id"] for doc, _ in vectorstore.similarity_search("attention", owner="admin")} == {records[0]["id"]}
