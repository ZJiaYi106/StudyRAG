/**
 * 重排模型管理面板
 * - 查询模型状态（未加载 / 加载中 / 已加载）
 * - 选择重排模型（从后端目录）
 * - 自动或手动加载本地模型，下载中轮询字节数和校验状态
 * - 卸载已加载模型
 * 未加载时仅保留原问题检索到的片段。
 */

import { useEffect, useState, useCallback } from "react";
import Icon from "./Icon";
import { getRerankerStatus, loadReranker, unloadReranker } from "../api/client";
import type { RerankerStatus } from "../types";

export default function RerankerPanel() {
  const [status, setStatus] = useState<RerankerStatus | null>(null);
  const [selected, setSelected] = useState<string>("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const refresh = useCallback(async () => {
    try {
      const s = await getRerankerStatus();
      setStatus(s);
      setError(s.error ?? null);
      if (s.loaded && s.model) {
        setSelected(s.model);
      } else if (!selected && s.available.length > 0) {
        const rec = s.available.find((m) => m.recommended) ?? s.available[0];
        setSelected(rec.path);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "获取状态失败");
    }
  }, [selected]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  // 加载中时轮询，直到 loading=false
  useEffect(() => {
    if (!status?.loading) return;
    let active = true;
    const poll = async () => {
      try {
        const s = await getRerankerStatus();
        if (!active) return;
        setStatus(s);
        setError(s.error ?? null);
        if (!s.loading) return;
      } catch {
        // 短暂网络错误后继续轮询。
      }
      if (active) timer = window.setTimeout(poll, 1000);
    };
    let timer = window.setTimeout(poll, 1000);
    return () => { active = false; window.clearTimeout(timer); };
  }, [status?.loading]);

  const handleLoad = async () => {
    setBusy(true);
    setError(null);
    try {
      await loadReranker(selected || undefined);
      // 即使紧接着的状态请求失败，也会继续轮询已接受的任务。
      setStatus((prev) => prev && { ...prev, loading: true, error: null });
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "加载请求失败");
    } finally {
      setBusy(false);
    }
  };

  const handleUnload = async () => {
    setBusy(true);
    setError(null);
    try {
      const s = await unloadReranker();
      setStatus(s);
    } catch (e) {
      setError(e instanceof Error ? e.message : "卸载失败");
    } finally {
      setBusy(false);
    }
  };

  const loaded = status?.loaded ?? false;
  const loading = status?.loading ?? false;
  const available = status?.available ?? [];
  const progress = status?.progress;
  const phase = {downloading: "正在下载", verifying: "校验文件", loading: "载入模型", ready: "校验通过"};
  const percent = progress && progress.total ? 100 * progress.completed / progress.total : 0;
  const badgeClass = loaded ? "ok" : loading ? "busy" : "idle";

  return (
    <details className="reranker-card" onToggle={(event) => { if (event.currentTarget.open) void refresh(); }}>
      <summary>
        <Icon name="layers" size={18} />
        重排模型
        <span className={`rerank-badge ${badgeClass}`}>
          {loaded ? "已加载" : loading && progress ? phase[progress.phase] + " " + percent.toFixed(0) + "%" : loading ? "加载中…" : error ? "加载失败" : "未加载"}
        </span>
        <Icon name="down" size={16} />
      </summary>
      <p className="section-description">
        {loaded ? "使用原问题逐条检查候选片段，过滤相关性过低的内容。" : "重排就绪前，仅使用原问题直接检索到的片段。"}
      </p>

      <label className="rerank-field">
        <span className="rerank-field-label">模型</span>
        <span className="select-shell"><select
          className="rerank-select"
          value={selected}
          onChange={(e) => setSelected(e.target.value)}
          disabled={loaded || loading || busy}
        >
          {available.length === 0 && <option value="">无可用模型</option>}
          {available.map((m) => (
            <option key={m.path} value={m.path}>
              {m.name} · {m.size}{m.recommended ? "（推荐）" : ""}
            </option>
          ))}
        </select><Icon name="down" size={16} /></span>
      </label>

      {progress && loading && (
        <div className="rerank-progress" role="status">
          <span>{phase[progress.phase]} · {percent.toFixed(1)}%</span>
          <progress aria-label="重排模型加载进度" value={progress.completed} max={progress.total} />
          <span>{(progress.completed / 1e6).toFixed(1)} / {(progress.total / 1e6).toFixed(1)} MB</span>
        </div>
      )}
      <div className="rerank-actions">
        {loaded ? (
          <button className="liquid btn-rerank-unload" onClick={handleUnload} disabled={busy || loading}>
            卸载模型
          </button>
        ) : (
          <button
            className="liquid btn-rerank-load"
            onClick={handleLoad}
            disabled={loading || busy || !selected}
          >
            {loading || busy ? "加载中…" : "加载模型"}
          </button>
        )}
      </div>

      {loaded && status?.model && (
        <p className="rerank-loaded-name">{status.model}{progress?.phase === "ready" && " · 文件校验通过"}</p>
      )}

      {error && <p className="upload-error rerank-error">{error}</p>}
    </details>
  );
}
