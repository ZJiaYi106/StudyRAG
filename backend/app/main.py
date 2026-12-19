"""
StudyRAG FastAPI 应用入口
启动: uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
"""

import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from starlette.concurrency import run_in_threadpool
from langchain_core.documents import Document
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.services import graph_jobs
from app.utils.registry import list_records, load_registry
from app.routers import documents, chat, auth, eval as eval_router, reranker

# --- 日志配置 ---
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


def _restore_documents():
    from app.services.vectorstore import get_vectorstore
    from app.services.retrievers.bm25_retriever import get_bm25_retriever

    documents.recover_documents()
    active = {r["id"]: r["filename"] for r in list_records()}
    data = get_vectorstore().get()
    chunks = []
    for text, meta in zip(data["documents"] or [], data["metadatas"] or []):
        doc_id = (meta or {}).get("document_id")
        if doc_id in active:
            chunks.append(Document(page_content=text, metadata={**meta, "filename": active[doc_id]}))
    get_bm25_retriever().replace_chunks(chunks)
    logger.info("BM25 索引已重建: %d 个片段", len(chunks))


# --- 应用生命周期管理 ---
@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用启动和关闭时的生命周期事件"""
    # 启动时
    logger.info("=" * 50)
    logger.info("StudyRAG 启动中...")
    logger.info(f"LLM 模型: {settings.llm_model}")
    logger.info("PDF 图表理解: %s", settings.llm_model if settings.pdf_vision_active else "已关闭")
    logger.info(f"Embedding 模型: {settings.embedding_model}")
    logger.info(f"上传目录: {settings.upload_dir}")

    # 确保上传目录存在
    os.makedirs(settings.upload_dir, exist_ok=True)

    try:
        await run_in_threadpool(_restore_documents)
    except Exception:
        logger.exception("恢复文档或重建 BM25 索引失败")
    else:
        try:
            await run_in_threadpool(graph_jobs.resume_pending)
        except Exception:
            logger.exception("图谱提取任务恢复失败")

    if settings.hybrid_enable_rerank and settings.rerank_autoload:
        try:
            from app.services.reranker import get_reranker_service
            started = get_reranker_service().start_load(settings.rerank_model_path)
            if started:
                logger.info(f"重排模型自动加载已触发（后台进行）: {settings.rerank_model_path}")
        except Exception as e:
            logger.warning(f"重排模型自动加载触发失败（不影响主流程）: {e}")

    logger.info("=" * 50)
    yield
    # 关闭时
    logger.info("StudyRAG 正在关闭...")


# --- 创建 FastAPI 应用 ---
app = FastAPI(
    title="StudyRAG",
    description="面向课程资料、论文和个人笔记的 RAG 知识库问答系统",
    version="0.1.0",
    lifespan=lifespan,
)

# --- CORS 中间件（允许前端跨域访问） ---
origins = [origin.strip() for origin in settings.cors_origins.split(",")]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- 注册路由 ---
app.include_router(auth.router)
app.include_router(documents.router)
app.include_router(chat.router)
app.include_router(eval_router.router)
app.include_router(reranker.router)


# --- 健康检查端点 ---
@app.get("/api/health", tags=["系统"])
def health_check():
    """进程存活与检索依赖可用性分开报告。"""
    from app.services.vectorstore import get_collection_stats

    try:
        records = load_registry()
        doc_count = sum(r.get("state", "ready") == "ready" for r in records)
        registry_status = "ok"
    except Exception:
        logger.exception("无法读取文档注册表")
        registry_status = "error"
        doc_count = None
    try:
        chunk_count = get_collection_stats()["count"]
        chroma_status = "ok"
    except Exception:
        logger.exception("无法读取 Chroma 统计")
        chroma_status = "error"
        chunk_count = None

    return {
        "status": "ok" if registry_status == chroma_status == "ok" else "degraded",
        "service": "StudyRAG",
        "version": "0.1.0",
        "graph_model": settings.llm_model if graph_jobs.enabled() else None,
        "chroma": chroma_status,
        "registry": registry_status,
        "document_count": doc_count,
        "chunk_count": chunk_count,
    }
