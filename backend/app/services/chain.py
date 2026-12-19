"""
RAG 问答服务（生产级检索链路）

链路：
  Query → Router(分类) → Rewriter(改写+HyDE)
       → 多查询 Dense+Sparse 粗排 → 去重合并
       → CrossEncoder Rerank 一次精排
       → 父块去重与回填 → LLM 生成回答

优化要点：
- 检索只跑一次，不在 Chain 里重复触发
- Rerank 只在最后统一跑一次（而非每条改写都跑）

并发设计（重要，防止服务级联冻结）：
- 本模块被 async 路由 await 调用。任何同步阻塞调用（检索、chain.invoke）
  都会阻塞事件循环，导致"一个用户提问、所有人无响应"。
  因此：检索链路在 _search_executor 线程池中执行；
  LLM 生成使用 chain.ainvoke / chain.astream 异步等待。
- 两个线程池严格分离：外层问答任务用 _search_executor，
  检索内部 Router/Rewriter 的 LLM 调用用 _llm_executor。
  若共用一个池，当并发请求数达到 max_workers 时，外层任务占满
  worker 又在同一池里等待内层任务，内层任务永远无法被调度，
  造成线程池饥饿死锁（所有请求挂起且不自愈）。
"""

import json
import logging
import asyncio
import queue
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, Any, AsyncGenerator, List

from langchain_core.output_parsers import StrOutputParser
from langchain_openai import ChatOpenAI

from app.config import settings
from app.services.prompt import NO_EVIDENCE, build_prompt_template, format_context
from app.services.citations import answer_with_sources, insufficient
from app.services.ocr import question_figures
from app.services.hybrid_searcher import get_hybrid_searcher
from app.services.query_rewriter import get_query_rewriter
from app.services.router import get_router
from app.services.reranker import get_reranker_service
from app.services.retrievers.bm25_retriever import keywords
from app.services.vectorstore import get_parent_texts
from app.models.search import SearchResult

logger = logging.getLogger(__name__)

# ================================================================
# 线程池（两层分离，防饥饿死锁）
# ================================================================
# 外层：每个问答请求的完整检索链路占一个 worker
_search_executor = ThreadPoolExecutor(max_workers=8, thread_name_prefix="rag-search")
# 内层：检索链路中的 LLM 辅助调用（Router 分类 / Rewriter 改写）
_llm_executor = ThreadPoolExecutor(max_workers=8, thread_name_prefix="rag-llm")

# 精排候选池下限，最终数量还受可用片段数限制。
RERANK_CANDIDATE_K = 10


def _sse(obj: dict) -> str:
    """把事件对象序列化为一行 SSE 数据帧"""
    return f"data: {json.dumps(obj, ensure_ascii=False)}\n\n"


def _diverse_top(ranked: list[SearchResult], limit: int) -> list[SearchResult]:
    """同一文档每多取一段，下一段的选择权重递减，保留入选片段的原始排名与分数。"""
    if len(ranked) <= limit:
        return ranked
    counts = Counter()
    remaining = list(range(len(ranked)))
    chosen = []
    keys = [r.document_id or r.filename or r.chunk_key for r in ranked]
    for _ in range(limit):
        index = max(remaining, key=lambda i: ranked[i].score / (1 + counts[keys[i]]))
        counts[keys[index]] += 1
        chosen.append(index)
        remaining.remove(index)
    return [ranked[i] for i in sorted(chosen)]


def _select_context(ranked: list[SearchResult], limit: int, owner: str) -> list[dict]:
    """先去掉重复父块，再挑选有依据的片段，最后按账号读取父块。"""
    refs = set()
    unique = []
    for result in ranked:
        ref = result.parent_ref
        if ref:
            if ref in refs:
                continue
            refs.add(ref)
        unique.append(result)
    selected = _diverse_top(unique, limit)
    refs = {r.parent_ref for r in selected if r.parent_ref}
    parents = get_parent_texts(refs, owner) if refs else {}
    context = []
    for result in selected:
        item = result.to_dict()
        if result.parent_ref in parents:
            item["content"] = parents[result.parent_ref]
        context.append(item)
    return context


def _full_search_sync(query: str, top_k: int | None, event_q: queue.Queue, owner: str = "") -> list[dict]:
    """在后台线程中运行检索，owner 用于多用户数据隔离"""
    def _emit(step: str, msg: str):
        event_q.put({"step": step, "message": msg})
        logger.info(f"[Progress] {step}: {msg}")

    if not keywords(query):
        return []
    searcher = get_hybrid_searcher()
    router = get_router()
    rewriter = get_query_rewriter()

    # Step 1: Router + Rewriter 并行
    # 注意：提交到 _llm_executor（与外层任务分池，防死锁）
    _emit("route", "正在分析问题类型并改写查询...")
    future_route = _llm_executor.submit(router.get_config, query)
    future_rewrite = _llm_executor.submit(rewriter.rewrite, query, True)

    route_config = future_route.result()
    rewritten_queries = future_rewrite.result()

    search_top_k = top_k if top_k is not None else route_config.get("top_k", settings.top_k)
    enable_sparse = settings.hybrid_enable_sparse and route_config.get("enable_sparse", True)
    enable_rerank = settings.hybrid_enable_rerank and route_config.get("enable_rerank", True)
    recall_k = max(search_top_k * 3, 20)

    _emit("rewrite", f"问题分类: {route_config.get('query_type','?')}，改写 {len(rewritten_queries)} 条查询，启动多路召回")

    # Step 2: 多路召回
    _emit("search", "正在执行语义检索和关键词检索..." if enable_sparse else "正在执行语义检索...")
    direct = set()
    best: dict[tuple, SearchResult] = {}
    # 改写与 HyDE 仅扩展语义召回。假设答案中的词不能作为关键词命中依据。
    for q in dict.fromkeys([query, *rewritten_queries]):
        results = searcher.search(
            q, top_k=recall_k, enable_sparse=enable_sparse and q == query,
            enable_rerank=False, owner=owner, rank_only=enable_sparse,
        )
        for result in results:
            key = result.chunk_key
            if q == query:
                direct.add(key)
            if key not in best or result.score > best[key].score:
                best[key] = result

    ordered = sorted(best.values(), key=lambda result: result.score, reverse=True)
    _emit("search", f"多路召回完成，共 {len(ordered)} 条候选")

    # 精排候选池至少覆盖最终请求的片段数。
    # 未启用、加载中或推理失败时，扩写结果不能独立成为证据。
    final = [item for item in ordered if item.chunk_key in direct]
    if enable_rerank and ordered:
        reranker = get_reranker_service()
        if reranker.is_ready():
            candidates = _diverse_top(ordered, max(RERANK_CANDIDATE_K, search_top_k))
            _emit("rerank", f"正在 Cross-Encoder 精排 {len(candidates)} 条候选...")
            try:
                # 只选通过原问题精排的片段，不用未经验证的候选补足数量。
                ranked = reranker.rerank(query, candidates, top_k=len(candidates))
                if reranker.is_ready():
                    final = ranked
            except Exception as exc:
                logger.warning("精排失败 (%s)，只保留原问题直接命中", type(exc).__name__)
                _emit("rerank", "精排暂不可用，已按原问题筛选")
        else:
            _emit("rerank", "重排模型尚未就绪，仅使用原问题直接命中的片段")

    final_dicts = _select_context(final, search_top_k, owner)
    _emit("done", f"检索完成，找到 {len(final_dicts)} 条相关片段" if final_dicts else "未找到相关资料")
    return final_dicts


def _build_llm() -> ChatOpenAI:
    """构建生成用的 ChatOpenAI 实例"""
    return ChatOpenAI(
        model=settings.llm_model,
        openai_api_key=settings.llm_api_key.get_secret_value(),
        openai_api_base=settings.llm_api_base,
        temperature=0.1,
    )


async def _answer_chain(question: str, retrieved: list[dict], owner: str):
    # 在工作线程读取和渲染原图。多模态内容只交给生成模型，不进入 SSE 来源。
    figures = await asyncio.to_thread(question_figures, question, retrieved, owner)
    return build_prompt_template(figures) | _build_llm() | StrOutputParser()


async def ask(question: str, owner: str = "", top_k: int | None = None) -> Dict[str, Any]:
    """异步问答：检索在线程池执行，LLM 异步生成，全程不阻塞事件循环"""
    event_q: queue.Queue = queue.Queue()
    loop = asyncio.get_running_loop()
    retrieved = await loop.run_in_executor(
        _search_executor, _full_search_sync, question, top_k, event_q, owner
    )
    if not retrieved:
        return {"answer": NO_EVIDENCE, "sources": []}

    context = format_context(retrieved)
    chain = await _answer_chain(question, retrieved, owner)
    answer = await chain.ainvoke({"context": context, "question": question})
    return answer_with_sources(answer, retrieved)


async def ask_stream(question: str, owner: str = "", top_k: int | None = None) -> AsyncGenerator[str, None]:
    """流式问答——SSE 检索进度 + LLM token 级逐字输出，owner 用于用户隔离"""
    event_q: queue.Queue = queue.Queue()
    loop = asyncio.get_running_loop()
    future = loop.run_in_executor(_search_executor, _full_search_sync, question, top_k, event_q, owner)

    # Phase 1: 实时转发检索进度事件（检索在后台线程，事件循环保持空闲）
    while not future.done() or not event_q.empty():
        try:
            evt = event_q.get_nowait()
            yield _sse(evt)
        except queue.Empty:
            await asyncio.sleep(0.1)

    # 排空最后的事件
    while not event_q.empty():
        yield _sse(event_q.get_nowait())

    # 检索线程若抛出异常，转为 SSE error 事件（响应已开始，无法再改 HTTP 状态码）
    try:
        retrieved = future.result()
    except Exception as e:
        logger.error(f"[问答SSE] 检索阶段失败: {e}")
        yield _sse({"step": "error", "message": f"检索失败: {e}"})
        return

    if not retrieved:
        yield _sse({"step": "result", "answer": NO_EVIDENCE, "sources": []})
        return

    # Phase 2: LLM 逐 token 流式生成（astream，等待期间不占用事件循环）
    yield _sse({"step": "generate", "message": "正在 LLM 生成回答..."})

    answer_parts: List[str] = []
    try:
        context = format_context(retrieved)
        chain = await _answer_chain(question, retrieved, owner)
        async for token in chain.astream({"context": context, "question": question}):
            answer_parts.append(token)
            if len(answer_parts) <= 64 and insufficient("".join(answer_parts)):
                yield _sse({"step": "result", "answer": NO_EVIDENCE, "sources": []})
                return
            yield _sse({"step": "token", "content": token})
    except Exception as e:
        logger.error(f"[问答SSE] LLM 生成失败: {e}")
        yield _sse({"step": "error", "message": f"生成失败: {e}"})
        return

    # Phase 3: 最终结果（前端收到后收尾）
    result = {"step": "result", **answer_with_sources("".join(answer_parts), retrieved)}
    yield _sse(result)
