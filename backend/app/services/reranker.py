"""
Cross-Encoder 重排序服务

精排（Cross-Encoder）：把 query 与候选拼接送入模型做二分类，
判断"这段能否回答这个问题"，比粗排（向量/关键词）更精确但更慢。

后台启动或手动加载。加载中和不可用时，问答仅保留原问题的直接命中。
"""

import logging
import threading
from dataclasses import replace
from concurrent.futures import ThreadPoolExecutor
from typing import List, Optional

from app.config import settings
from app.services.interfaces import BaseReranker
from app.services.local_bge import LocalBGE, MODEL_ID
from app.models.search import SearchResult

logger = logging.getLogger(__name__)

# ================================================================
# 可选重排模型目录（前端选择器数据源）
# 新增模型只需在此追加一项，前端自动出现新选项
# ================================================================
RERANKER_CATALOG: list[dict] = [
    {
        "id": "bge-reranker-v2-m3",
        "path": "BAAI/bge-reranker-v2-m3",
        "name": "bge-reranker-v2-m3",
        "size": "2.27 GB",
        "desc": "多语言重排，原始权重",
        "recommended": settings.rerank_model_path != MODEL_ID,
    },
    {
        "id": MODEL_ID,
        "path": MODEL_ID,
        "name": "BGE v2 M3 · INT8",
        "size": "588 MB",
        "desc": "本机 CPU 推理，文件保存到项目的 backend/models 目录",
        "recommended": settings.rerank_model_path == MODEL_ID,
    },
]

# 加载专用单线程池（模型下载/装载耗时，独占线程，避免与检索池争用）
_load_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="rerank-load")


class RerankerService:
    """重排模型管理单例：加载 / 卸载 / 状态查询 / 精排"""

    def __init__(self):
        self._model: Optional[object] = None
        self._loaded_path: Optional[str] = None
        self._loading: bool = False
        self._error: Optional[str] = None
        self._progress: dict | None = None
        self._lock = threading.Lock()

    # ---------- 状态 ----------
    def status(self) -> dict:
        with self._lock:
            return {
                "loaded": self._model is not None,
                "loading": self._loading,
                "model": self._loaded_path,
                "error": self._error,
                "progress": self._progress,
                "available": RERANKER_CATALOG,
            }

    def is_ready(self) -> bool:
        """模型是否已就绪，可用于精排"""
        return self._model is not None

    # ---------- 加载 / 卸载 ----------
    def _update_progress(self, phase: str, completed: int, total: int) -> None:
        with self._lock:
            self._progress = {"phase": phase, "completed": completed, "total": total}

    def _construct(self, model_path: str):
        """构造 CrossEncoder 实例（单独方法，便于测试 mock）"""
        if model_path == MODEL_ID:
            return LocalBGE(self._update_progress)
        from sentence_transformers import CrossEncoder
        from torch.nn import Sigmoid
        return CrossEncoder(model_path, trust_remote_code=False, activation_fn=Sigmoid())

    def _load_reserved(self, model_path: str) -> None:
        logger.info(f"[Reranker] 开始加载模型: {model_path} ...")
        try:
            model = self._construct(model_path)
        except Exception as e:
            with self._lock:
                self._error = str(e)
                self._loading = False
            logger.error(f"[Reranker] 模型加载失败: {e}")
        else:
            with self._lock:
                self._model = model
                self._loaded_path = model_path
                if self._progress:
                    self._progress = {**self._progress, "phase": "ready"}
                self._loading = False
            logger.info(f"[Reranker] 模型加载完成: {model_path}")

    def start_load(self, model_path: str) -> bool:
        """异步触发加载（立即返回）；返回 False 表示当前已在加载"""
        with self._lock:
            if self._loading:
                return False
            self._loading = True
            self._error = None
            self._progress = None
        try:
            _load_executor.submit(self._load_reserved, model_path)
        except Exception as exc:
            with self._lock:
                self._loading = False
                self._error = str(exc)
            raise
        return True

    def unload(self) -> bool:
        """卸载模型，释放内存"""
        with self._lock:
            if self._loading:
                return False
            self._model = None
            self._loaded_path = None
            self._error = None
            self._progress = None
        logger.info("[Reranker] 模型已卸载，释放内存")
        return True

    # ---------- 精排 ----------
    def rerank(
        self,
        query: str,
        candidates: List[SearchResult],
        top_k: int = 4,
    ) -> List[SearchResult]:
        """
        对候选结果精排。模型未加载时降级为直接截断返回（不报错）。
        """
        model = self._model  # 读指针；加载中可能为 None（此时降级跳过）
        if model is None or not candidates:
            return candidates[:top_k]

        pairs = [(query, c.content) for c in candidates]
        scores = model.predict(pairs, show_progress_bar=False)

        ranked = [
            replace(item, score=round(float(score), 4), source="rerank")
            for item, score in zip(candidates, scores, strict=True)
            if settings.rerank_min_score <= float(score) <= 1.0
        ]
        ranked.sort(key=lambda x: x.score, reverse=True)
        logger.info("[Reranker] 精排 %d 条，%d 条达到阈值", len(candidates), len(ranked))
        return ranked[:top_k]


# 全局单例
_reranker_service = RerankerService()


def get_reranker_service() -> RerankerService:
    return _reranker_service


class CrossEncoderReranker(BaseReranker):
    """兼容旧调用方：委托给 RerankerService 单例"""

    def rerank(
        self,
        query: str,
        candidates: List[SearchResult],
        top_k: int = 4,
    ) -> List[SearchResult]:
        return get_reranker_service().rerank(query, candidates, top_k=top_k)
