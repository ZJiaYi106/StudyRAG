/**
 * StudyRAG 前端类型定义
 * 与后端 Pydantic 模型一一对应
 */

/** 分块策略 */
export type ChunkStrategy =
  | "recursive" | "token" | "character" | "structure"
  | "semantic" | "sliding_window" | "parent_child";

/** 文档列表项 */
export interface DocumentListItem {
  id: string;
  filename: string;
  file_type: string;
  chunk_count: number;
  chunk_strategy: ChunkStrategy;
  created_at: string;
  graph_status: "local" | "pending" | "ready" | "failed";
}

export interface GraphEdge {
  source: string;
  target: string;
  kind: "reference" | "semantic";
  score: number | null;
}

export interface DocumentGraph {
  nodes: DocumentListItem[];
  edges: GraphEdge[];
}

export interface GraphSource {
  document_id: string;
  location: string;
  excerpt: string;
}

export interface GraphEntry {
  id: string;
  label: string;
  kind: "topic" | "concept";
  sources: GraphSource[];
}

export interface KnowledgeGraph extends DocumentGraph {
  entries: GraphEntry[];
  sections: GraphSource[];
}

/** 上传响应 */
export interface DocumentUploadResponse {
  id: string;
  filename: string;
  file_type: string;
  page_count: number;
  chunk_count: number;
  chunk_strategy: ChunkStrategy;
  created_at: string;
}

/** 上传选项 */
export interface UploadOptions {
  chunkStrategy?: ChunkStrategy;
  chunkSize?: number;
  chunkOverlap?: number;
  parentSize?: number;
  parentOverlap?: number;
  semanticThreshold?: number;
}

/** 注册请求 */
export interface RegisterRequest {
  username: string;
  password: string;
}

/** 登录请求 */
export interface LoginRequest {
  username: string;
  password: string;
}

/** JWT Token 响应 */
export interface TokenResponse {
  access_token: string;
  token_type: string;
}

/** 当前用户信息 */
export interface UserInfo {
  username: string;
  created_at: string;
}

/** 删除响应 */
export interface DeleteResponse {
  message: string;
}

/** 引用来源 */
export interface SourceInfo {
  filename: string;
  page: number | null;
  page_end?: number | null;
  chapter: string | null;
  excerpt: string;
  score: number;
}

/** 问答请求 */
export interface ChatRequest {
  question: string;
  top_k?: number;
}

/** 问答响应 */
export interface ChatResponse {
  answer: string;
  sources: SourceInfo[];
  question: string;
}

/** 健康检查 */
export interface HealthStatus {
  status: string;
  service: string;
  version: string;
  graph_model?: string | null;
  chroma?: string;
  document_count?: number | null;
  chunk_count?: number | null;
  registry?: string;
}

/** 重排模型选项 */
export interface RerankerModelOption {
  id: string;
  path: string;
  name: string;
  size: string;
  desc: string;
  recommended?: boolean;
}

/** 重排模型状态 */
export interface RerankerStatus {
  progress?: {
    phase: "downloading" | "verifying" | "loading" | "ready";
    completed: number;
    total: number;
  } | null;
  loaded: boolean;
  loading: boolean;
  model: string | null;
  error: string | null;
  available: RerankerModelOption[];
}
