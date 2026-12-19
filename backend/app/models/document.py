"""
文档相关的 Pydantic 数据模型
定义 API 请求/响应的数据结构，确保类型安全
"""

from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field


class DocumentUploadResponse(BaseModel):
    """上传文档成功后的响应"""
    id: str = Field(..., description="文档唯一标识（UUID）")
    filename: str = Field(..., description="原始文件名")
    file_type: str = Field(..., description="文件类型：pdf、markdown、txt、docx、pptx、excel")
    page_count: int = Field(..., description="文档总页数 / 幻灯片数 / 工作表数 / 章节数")
    chunk_count: int = Field(..., description="切分后的文本片段数")
    chunk_strategy: str = Field(..., description="使用的分块策略")
    created_at: datetime = Field(..., description="上传时间")


class DocumentListItem(BaseModel):
    """文档列表中的单个文档信息"""
    id: str
    filename: str
    file_type: str
    chunk_count: int
    chunk_strategy: str = "recursive"
    created_at: datetime
    graph_status: Literal["local", "pending", "ready", "failed"] = "local"


class GraphEdge(BaseModel):
    source: str
    target: str
    kind: Literal["reference", "semantic"]
    score: float | None = None


class DocumentGraph(BaseModel):
    nodes: list[DocumentListItem]
    edges: list[GraphEdge]


class GraphSource(BaseModel):
    document_id: str
    location: str
    excerpt: str


class GraphEntry(BaseModel):
    id: str
    label: str
    kind: Literal["topic", "concept"]
    sources: list[GraphSource]


class KnowledgeGraph(DocumentGraph):
    entries: list[GraphEntry]
    sections: list[GraphSource]


class GraphExplanationRequest(BaseModel):
    entry_id: str = Field(min_length=1, max_length=180)


class DeleteResponse(BaseModel):
    """删除操作的响应"""
    message: str = Field(..., description="操作结果描述")
