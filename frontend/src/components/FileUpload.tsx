import { useRef, useState, type DragEvent } from "react";
import { uploadDocument } from "../api/client";
import { strategies, strategyKeys, fieldsFor, uploadSettings, type Draft } from "../chunkStrategies";
import type { ChunkStrategy } from "../types";
import ChunkGuide from "./ChunkGuide";
import Icon from "./Icon";

interface Props { onUploaded: () => void; }

const ALLOWED_EXTS = [".pdf", ".md", ".markdown", ".txt", ".docx", ".pptx", ".xlsx", ".xls"];

export default function FileUpload({ onUploaded }: Props) {
  const [dragOver, setDragOver] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [strategy, setStrategy] = useState<ChunkStrategy>("recursive");
  const [drafts, setDrafts] = useState<Partial<Record<ChunkStrategy, Draft>>>({});
  const fileInputRef = useRef<HTMLInputElement>(null);
  const draft = drafts[strategy] ?? {};
  const entry = strategies[strategy];
  const { options, error: settingsError } = uploadSettings(strategy, draft);

  const select = (next: ChunkStrategy) => {
    setStrategy(next);
    setError(null);
  };
  const saveDraft = (next: Draft) => {
    setDrafts(prev => ({ ...prev, [strategy]: next }));
    setError(null);
  };

  const handleFile = async (file: File) => {
    if (uploading || !options) return;
    const ext = "." + file.name.split(".").pop()?.toLowerCase();
    if (!ALLOWED_EXTS.includes(ext)) {
      setError(`不支持「${ext}」，请上传 PDF、Markdown、Word、PPT、Excel、TXT`); return;
    }
    if (file.size > 50 * 1024 * 1024) { setError("文件不能超过 50MB"); return; }
    setError(null);
    setUploading(true);
    try {
      await uploadDocument(file, options);
      onUploaded();
    } catch (err) {
      setError(err instanceof Error ? err.message : "上传失败");
    } finally { setUploading(false); }
  };

  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setDragOver(false);
    const file = e.dataTransfer.files[0];
    if (file) void handleFile(file);
  };

  return (
    <div className="file-upload">
      <div className="chunk-options">
        <div className="chunk-option-row chunk-option-heading">
          <label className="chunk-label" htmlFor="chunk-strategy">分块策略</label>
          <ChunkGuide selected={strategy} onSelect={select} disabled={uploading} />
        </div>
        <div className="chunk-option-row">
          <div className="select-shell"><select id="chunk-strategy" className="chunk-select" value={strategy}
            onChange={e => select(e.target.value as ChunkStrategy)} disabled={uploading}>
            {strategyKeys.map(name => <option key={name} value={name}>{strategies[name].label}</option>)}
          </select><Icon name="down" size={16} /></div>
          <button className="liquid btn-advanced-toggle" onClick={() => setShowAdvanced(!showAdvanced)}
            aria-expanded={showAdvanced} type="button">
            <Icon name="sliders" size={16} />{showAdvanced ? "收起参数" : "高级参数"}
          </button>
        </div>
        <p className="strategy-desc swap-in" key={strategy} aria-live="polite">{entry.summary}</p>
        {showAdvanced && (
          <div className="advanced-options">
            {fieldsFor(strategy).map(field => (
              <div className="advanced-row" key={field.key}>
                <label htmlFor={field.key}>{field.label}</label>
                <input type="number" className="chunk-number" id={field.key}
                  placeholder={String(field.initial)} min={field.min} max={field.max}
                  step={field.key === "semanticThreshold" ? "any" : 1}
                  value={draft[field.key] ?? String(field.initial)}
                  onChange={e => saveDraft({ ...draft, [field.key]: e.target.value })} disabled={uploading} />
                <span className="advanced-unit">{field.unit}</span>
              </div>
            ))}
            {strategy === "semantic" && <p className="strategy-desc">相邻句相似度低于阈值时切开。阈值越高，切分越细。</p>}
            {strategy === "sliding_window" && options && (
              <p className="strategy-desc">每次向前移动 {options.chunkSize! - options.chunkOverlap!} 个字符。</p>
            )}
            {strategy === "parent_child" && <p className="strategy-desc">检索匹配子块，回答使用父块。</p>}
            <button className="reset-chunks" type="button" onClick={() => saveDraft({})} disabled={uploading}>
              恢复推荐值
            </button>
          </div>
        )}
        {settingsError && <p role="alert" className="upload-error">{settingsError}</p>}
      </div>

      <button type="button" disabled={uploading || !!settingsError}
        className={`drop-zone ${dragOver ? "drag-over" : ""} ${uploading ? "uploading" : ""}`}
        onDragOver={e => { e.preventDefault(); setDragOver(true); }}
        onDragLeave={() => setDragOver(false)}
        onDrop={onDrop}
        onClick={() => fileInputRef.current?.click()}
      >
        {uploading ? (
          <><span className="spinner" /><span role="status">正在使用{entry.label}处理文档…</span></>
        ) : (
          <>
            <span className="liquid icon-button drop-icon"><Icon name="upload" size={21} /></span>
            <span className="drop-copy"><span className="link">选择文件</span> 或拖放到这里</span>
            <span className="drop-hint">PDF · Markdown · Word · PPT · Excel · TXT</span>
          </>
        )}
      </button>
      <input ref={fileInputRef} type="file" accept={ALLOWED_EXTS.join(",")} hidden
        onChange={e => { const f = e.target.files?.[0]; e.target.value = ""; if (f) void handleFile(f); }} />
      {error && <p role="alert" className="upload-error">{error}</p>}
    </div>
  );
}
