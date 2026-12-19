"""
测试全局配置
使用 FastAPI dependency_overrides 绕过认证依赖
"""

import os
from unittest.mock import patch

import pytest

with patch.dict(os.environ, {
    "LLM_API_KEY": "offline-test", "EMBEDDING_API_KEY": "offline-test",
    "EMBEDDING_MODEL": "text-embedding-3-small", "PDF_VISION_ENABLED": "true",
    "LLM_API_BASE": "http://127.0.0.1:1/v1", "EMBEDDING_API_BASE": "http://127.0.0.1:1/v1",
    "CHROMA_MODE": "embedded",
    "RERANK_MODEL_PATH": "BAAI/bge-reranker-v2-m3",
    "RERANK_AUTOLOAD": "false", "ANONYMIZED_TELEMETRY": "false", "GRAPH_EXTRACTION_ENABLED": "false",
}):
    from app.main import app

from app.config import settings
from app.services import hybrid_searcher, vectorstore
from app.services.retrievers import bm25_retriever
from app.utils import hash_store, registry
from app.utils.auth import get_current_user


@pytest.fixture(autouse=True)
def isolate_documents(monkeypatch, tmp_path):
    monkeypatch.setenv("ANONYMIZED_TELEMETRY", "false")
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path / "uploads"))
    monkeypatch.setattr(registry, "get_registry_path", lambda: str(tmp_path / "docs.json"))
    monkeypatch.setattr(hash_store, "_get_store_path", lambda: str(tmp_path / "hashes.json"))
    monkeypatch.setattr(vectorstore, "CHROMA_PERSIST_DIR", str(tmp_path / "chroma"))
    monkeypatch.setattr(vectorstore, "_vectorstore", None)
    monkeypatch.setattr(bm25_retriever, "_bm25_instance", bm25_retriever.BM25Retriever())
    monkeypatch.setattr(hybrid_searcher, "_hybrid_searcher", None)


async def _mock_get_current_user() -> str:
    """测试用：返回一个固定的测试用户名，跳过 JWT 验证"""
    return "test_user"


@pytest.fixture(autouse=True)
def override_auth():
    """自动在每个测试中覆盖 get_current_user 依赖"""
    original = app.dependency_overrides.get(get_current_user)
    app.dependency_overrides[get_current_user] = _mock_get_current_user
    yield
    # 恢复原始依赖
    if original is not None:
        app.dependency_overrides[get_current_user] = original
    else:
        app.dependency_overrides.pop(get_current_user, None)
