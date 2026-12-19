/**
 * 文档列表组件
 * 展示已上传文档，支持删除
 */

import { deleteDocument } from "../api/client";
import Icon from "./Icon";
import { strategies } from "../chunkStrategies";
import type { DocumentListItem } from "../types";

interface Props {
  docs: DocumentListItem[];
  loading: boolean;
  error: string | null;
  onDeleted: (id: string) => void;
  onLocate?: (id: string) => void;
}

export default function DocList({ docs, loading, error, onDeleted, onLocate }: Props) {
  const handleDelete = async (id: string, filename: string) => {
    if (!confirm(`确定要删除「${filename}」吗？\n删除后将无法恢复。`)) return;
    try {
      await deleteDocument(id);
      onDeleted(id);
    } catch (err) {
      alert(err instanceof Error ? err.message : "删除失败");
    }
  };

  if (loading) return <p className="muted">加载中...</p>;
  if (error) return <p className="upload-error">{error}</p>;

  return (
    <div className="doc-list">
      {docs.length === 0 ? (
        <p className="muted">上传的资料会显示在这里。</p>
      ) : (
        <ul>
          {docs.map((doc) => (
            <li key={doc.id} className="doc-item">
              <div className="doc-info">
                <span className="doc-icon"><Icon name="file" size={19} /></span>
                <div className="doc-meta">
                  {onLocate
                    ? <button type="button" className="doc-name" title={`在图谱中定位 ${doc.filename}`}
                        onClick={() => onLocate(doc.id)}>{doc.filename}</button>
                    : <span className="doc-name" title={doc.filename}>{doc.filename}</span>}
                  <span className="doc-detail">
                    {strategies[doc.chunk_strategy]?.label ?? doc.chunk_strategy} · {doc.chunk_count}
                    {doc.chunk_strategy === "parent_child" ? " 个子块" : " 个片段"}
                    {" · "}{doc.graph_status === "pending" ? <span className="doc-extracting">提取主题和概念中…</span>
                      : doc.graph_status === "failed" ? <span title="可在图谱控制中补提取">已用本地分类</span>
                      : new Date(doc.created_at).toLocaleDateString("zh-CN")}
                  </span>
                </div>
              </div>
              <button
                className="btn-delete"
                onClick={() => handleDelete(doc.id, doc.filename)}
                title="删除文档" aria-label={`删除 ${doc.filename}`}
              >
                <Icon name="trash" size={16} />
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
