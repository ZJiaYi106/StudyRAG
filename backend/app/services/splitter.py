"""统一创建基础及文档级分块器，并为检索片段分配文档内唯一序号。"""

import logging
from typing import List, Optional

from langchain_core.documents import Document
from langchain_text_splitters import CharacterTextSplitter, RecursiveCharacterTextSplitter

from app.config import settings
from app.services.chunking import DocumentSplitter, UnicodeTokenSplitter
from app.services.interfaces import BaseSplitter

logger = logging.getLogger(__name__)


# ================================================================
# PDF 专用分隔符：优先在段落和句号处切断
# ================================================================
PDF_SEPARATORS = [
    "\n\n",     # 段落间空行（最优先）
    "\n",       # 换行
    "。",       # 中文句号
    ". ",       # 英文句号+空格
    "；",       # 中文分号
    "，",       # 中文逗号
    " ",        # 空格
    "",         # 逐字符切分（最后手段）
]

# ================================================================
# Markdown 专用分隔符：优先在章节和代码块边界切断
# ================================================================
MARKDOWN_SEPARATORS = [
    "\n## ",    # H2 标题（最高的非 H1 层级）
    "\n### ",   # H3 标题
    "\n#### ",  # H4 标题
    "\n```\n",  # 代码块结束到下一段
    "\n\n",     # 段落间空行
    "\n",       # 换行
    "。",       # 中文句号
    ". ",       # 英文句号+空格
    " ",        # 空格
    "",         # 逐字符切分（最后手段）
]

# ================================================================
# TXT / DOCX / PPTX: 通用文本分隔符
# ================================================================
GENERAL_SEPARATORS = [
    "\n\n",     # 段落间空行
    "\n",       # 换行
    "。",       # 中文句号
    ". ",       # 英文句号+空格
    "！",       # 中文感叹号
    "？",       # 中文问号
    "；",       # 中文分号
    "，",       # 中文逗号
    " ",        # 空格
    "",         # 逐字符切分
]

# ================================================================
# Excel: 表格数据以换行为主
# ================================================================
EXCEL_SEPARATORS = [
    "\n\n",     # 工作表之间的空行
    "\n",       # 行分隔（最常用）
    " | ",      # 表格单元格分隔
    " ",        # 空格
    "",         # 逐字符切分
]


# ================================================================
# 文件类型 → 分隔符 映射
# ================================================================
SEPARATOR_MAP = {
    "pdf":      PDF_SEPARATORS,
    "markdown": MARKDOWN_SEPARATORS,
    "txt":      GENERAL_SEPARATORS,
    "docx":     GENERAL_SEPARATORS,
    "pptx":     GENERAL_SEPARATORS,
    "excel":    EXCEL_SEPARATORS,
}

VALID_STRATEGIES = {
    "recursive", "token", "character", "structure", "semantic", "parent_child", "sliding_window",
}


def get_separators(file_type: str) -> List[str]:
    return SEPARATOR_MAP.get(file_type, PDF_SEPARATORS)


def get_splitter(
    file_type: str = "pdf",
    strategy: str = "recursive",
    chunk_size: int | None = None,
    chunk_overlap: int | None = None,
    *,
    parent_size: int | None = None,
    parent_overlap: int | None = None,
    semantic_threshold: float | None = None,
):
    """普通策略沿用全局设置。父子分块的 chunk_size 和 chunk_overlap 描述子块。"""
    if strategy not in VALID_STRATEGIES:
        raise ValueError(f"无效的分块策略「{strategy}」，可选: {', '.join(sorted(VALID_STRATEGIES))}")
    if strategy != "parent_child" and (parent_size is not None or parent_overlap is not None):
        raise ValueError("只有父子分块支持父块大小和重叠参数")
    if strategy != "semantic" and semantic_threshold is not None:
        raise ValueError("只有语义分块支持相似度阈值")

    size = 400 if strategy == "parent_child" else settings.chunk_size
    overlap = 80 if strategy == "parent_child" else settings.chunk_overlap
    if chunk_size is not None:
        size = chunk_size
    if chunk_overlap is not None:
        overlap = chunk_overlap
    elif overlap >= size:
        overlap = size // 5
    if not 0 <= overlap < size:
        raise ValueError("重叠大小必须大于等于 0，且小于分块大小")

    if strategy == "token":
        return UnicodeTokenSplitter(chunk_size=size, chunk_overlap=overlap)
    if strategy == "character":
        return CharacterTextSplitter(
            separator="", chunk_size=size, chunk_overlap=overlap,
            keep_separator=True, add_start_index=True,
        )
    separators = get_separators(file_type)
    if strategy == "recursive":
        return RecursiveCharacterTextSplitter(
            separators=separators, chunk_size=size, chunk_overlap=overlap,
            add_start_index=True, keep_separator=True,
        )

    splitter = DocumentSplitter(file_type, strategy, size, overlap, separators)
    if strategy == "parent_child":
        if parent_size is not None:
            splitter.parent_size = parent_size
        if parent_overlap is not None:
            splitter.parent_overlap = parent_overlap
        elif splitter.parent_overlap >= splitter.parent_size:
            splitter.parent_overlap = splitter.parent_size // 10
        if size >= splitter.parent_size:
            raise ValueError("子块大小必须小于父块大小")
        if not 0 <= splitter.parent_overlap < splitter.parent_size:
            raise ValueError("父块重叠必须大于等于 0，且小于父块大小")
    if semantic_threshold is not None:
        if not 0 <= semantic_threshold <= 1:
            raise ValueError("语义相似度阈值应在 0 到 1 之间")
        splitter.semantic_threshold = semantic_threshold
    return splitter


def split_documents(
    docs: List[Document],
    file_type: str = "pdf",
    strategy: str = "recursive",
    chunk_size: Optional[int] = None,
    chunk_overlap: Optional[int] = None,
    **options,
) -> List[Document]:
    """只返回需要建立向量和关键词索引的片段。"""
    if not docs:
        return []
    splitter = get_splitter(file_type, strategy, chunk_size, chunk_overlap, **options)
    chunks = splitter.split_documents(docs)
    for index, chunk in enumerate(chunks):
        chunk.metadata.update(chunk_index=index, chunk_strategy=strategy)
    logger.info("分块完成 (%s / %s): %d → %d", file_type, strategy, len(docs), len(chunks))
    return chunks


class SplitterService(BaseSplitter):
    def split(
        self,
        docs: List[Document],
        strategy: str = "recursive",
        chunk_size: Optional[int] = None,
        chunk_overlap: Optional[int] = None,
        **options,
    ) -> List[Document]:
        return split_documents(docs, "pdf", strategy, chunk_size, chunk_overlap, **options)
