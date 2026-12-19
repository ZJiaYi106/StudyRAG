"""
StudyRAG 配置管理
使用 pydantic-settings 从 .env 文件加载配置
所有密钥类配置绝不硬编码，必须从环境变量读取
"""

from pathlib import Path

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings

BACKEND_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    """应用配置，自动从 .env 文件和环境变量中加载"""

    # --- LLM 配置（OpenAI API 兼容接口） ---
    # SecretStr: 防止密钥在日志或 print(settings) 时泄露
    # 取值时需要用 .get_secret_value() 方法
    llm_api_key: SecretStr
    llm_api_base: str = "https://api.openai.com/v1"
    llm_model: str = "gpt-4o"
    graph_extraction_enabled: bool = True

    # --- Embedding 配置（OpenAI API 兼容接口） ---
    embedding_api_key: SecretStr
    embedding_api_base: str = "https://api.openai.com/v1"
    embedding_model: str = "text-embedding-3-small"

    # 开启后，PDF 图表和问答共用同一套 LLM 配置。离线导入时禁止发送图片。
    pdf_vision_enabled: bool = False

    @property
    def pdf_vision_active(self) -> bool:
        return self.pdf_vision_enabled and bool(self.llm_api_key.get_secret_value().strip())

    # --- Chroma 向量数据库 ---
    chroma_mode: str = "embedded"      # "embedded"（本地）或 "remote"（Docker 服务）
    chroma_host: str = "chroma"        # remote 模式下的主机名
    chroma_port: int = 8000            # remote 模式下的端口
    chroma_collection: str = "studyarag_docs"

    # --- 上传文件存储路径 ---
    # 默认值指向 backend/data/uploads（本地开发），Docker 中通过环境变量覆盖
    upload_dir: str = "data/uploads"

    # --- 文本切分参数 ---
    chunk_strategy: str = Field(
        default="recursive",
        description="默认分块策略：recursive / token / character / structure / semantic / sliding_window / parent_child",
    )
    chunk_size: int = Field(default=1000, ge=50, le=8000)
    chunk_overlap: int = Field(default=200, ge=0, le=2000)

    # --- 检索参数 ---
    top_k: int = Field(default=4, ge=1, le=20)
    similarity_threshold: float = Field(default=0.5, ge=0.0, le=1.0)
    sparse_min_coverage: float = Field(default=0.50, ge=0.0, le=1.0)
    rerank_min_score: float = Field(default=0.25, ge=0.0, le=1.0)

    # --- JWT 认证 ---
    jwt_secret: str = "studyarag-secret-change-in-production"
    jwt_expire_days: int = 7

    # --- PDF OCR ---
    pdf_ocr_min_chars: int = 50  # 页面文本少于该值则自动 OCR

    # --- 混合检索开关 ---
    hybrid_enable_sparse: bool = True       # BM25 关键词检索
    hybrid_enable_rerank: bool = True
    rerank_model_path: str = "BAAI/bge-reranker-v2-m3"
    # 在后台加载，不阻塞服务启动。离线测试可显式关闭。
    rerank_autoload: bool = False

    # --- CORS ---
    cors_origins: str = "http://localhost:5173,http://localhost:3000"

    @field_validator("upload_dir")
    @classmethod
    def resolve_upload_dir(cls, value: str) -> str:
        return str(BACKEND_DIR / value)

    # 兼容旧的 backend/.env，环境变量仍优先于文件。
    model_config = {
        "env_file": (BACKEND_DIR.parent / ".env", BACKEND_DIR / ".env"),
        "env_file_encoding": "utf-8",
        "extra": "ignore",  # 忽略 .env 中未定义的额外字段
    }


# 全局单例，应用启动时加载一次
settings = Settings()
