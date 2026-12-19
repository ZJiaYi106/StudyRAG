import { lazy, Suspense, useEffect, useState } from "react";
import type { Theme } from "./ThemeToggle";
import type { DocumentListItem, HealthStatus } from "../types";
import FileUpload from "./FileUpload";
import DocList from "./DocList";
import ChatPanel from "./ChatPanel";
import RerankerPanel from "./RerankerPanel";
import Icon from "./Icon";
import GlassTabs from "./GlassTabs";
import "../styles/workspace.css";

const GraphPanel = lazy(() => import("./GraphPanel"));
type Mode = "chat" | "graph";

interface Props {
  docs: DocumentListItem[];
  loading: boolean;
  error: string | null;
  health: HealthStatus | null;
  healthError: string | null;
  onUploaded: () => void;
  onDeleted: (id: string) => void;
  onRetry: () => void;
  theme: Theme;
}

export default function Workspace({ docs, loading, error, health, healthError, onUploaded, onDeleted, onRetry, theme }: Props) {
  const [mode, setMode] = useState<Mode>(() => window.location.hash === "#graph" ? "graph" : "chat");
  const [library, setLibrary] = useState<boolean | null>(mode === "graph" ? false : null);
  const [wide, setWide] = useState(false);
  const [locate, setLocate] = useState<{ id: string } | null>(null);
  // 兼容旧书签。页内切换只修改工作区的视图，不增加浏览器历史。
  useEffect(() => {
    if (location.hash === "#graph") history.replaceState(history.state, "", location.pathname + location.search);
  }, []);
  const ready = health?.status === "ok" && health.chroma === "ok";
  const status = ready ? "检索在线" : health ? "检索暂不可用" : healthError ? "服务离线" : "连接中";
  const count = docs.reduce((sum, doc) => sum + doc.chunk_count, 0);
  const graphModel = health?.graph_model === "deepseek-v4.1-flash" ? "DeepSeek V4.1 Flash" : health?.graph_model;
  const selected = (library ?? !docs.length) ? "library" : mode;

  function switchView(next: Mode | "library") {
    if (next !== "graph") { setWide(false); setLocate(null); }
    setLibrary(next === "library");
    if (next !== "library") setMode(next);
  }

  return (
    <>
      <GlassTabs<"library" | Mode> label="切换工作区" className="mobile-panels" value={selected}
        options={[{ value: "library", label: "资料库" }, { value: "chat", label: "知识库问答" },
          { value: "graph", label: "关系图谱" }]}
        onChange={switchView} />
      <main className="workspace" data-view={selected} data-wide={wide || undefined}>
        <aside className="sidebar" aria-label="资料库">
          <div className="workspace-heading">
            <h1><Icon name="library" size={22} />资料库</h1>
            <span key={count} className="stats swap-in">{docs.length} 份资料 · {count} 个片段</span>
          </div>
          <div className="library-scroll">
            <section className="upload-section">
              <h2>添加新资料</h2>
              {graphModel && <details className="upload-model">
                <summary><Icon name="spark" size={14} />自动提取主题与概念</summary>
                <p>入库后将标题和最多 16 个片段的抽样文字发送给 {graphModel}。同账号下内容相同的文件复用已有结果。</p>
              </details>}
              <FileUpload onUploaded={() => { onUploaded(); setLibrary(false); }} />
            </section>
            <section className="library-section">
              <h2>已收录资料</h2>
              <DocList docs={docs} loading={loading} error={error} onDeleted={onDeleted}
                onLocate={mode === "graph" ? id => { setLocate({ id }); setLibrary(false); } : undefined} />
            </section>
            <RerankerPanel />
          </div>
        </aside>
        <section className="chat-panel" data-mode={mode}>
          <header className="chat-header">
            <h2 className="mobile-chat-heading"><Icon name="message" size={20} />知识库问答</h2>
            <GlassTabs<Mode> label="切换资料视图" className="view-picker" value={mode}
              options={[
                { value: "chat", label: <><Icon name="message" size={16} />知识库问答</> },
                { value: "graph", label: <><Icon name="graph" size={17} />关系图谱</> },
              ]} onChange={switchView} />
            <span className={`server-status ${ready ? "ready" : ""}`} title={health ? `${health.service} ${health.version} · Chroma ${health.chroma}` : healthError ?? ""}>
              <i />{status}
            </span>
          </header>
          <ChatPanel hasDocuments={docs.length > 0} onLibrary={() => setLibrary(true)} />
          {mode === "graph" && (
            <Suspense fallback={<div className="graph-opening" role="status">正在打开图谱…</div>}>
              <GraphPanel docs={docs} loading={loading} error={error} theme={theme} locate={locate} model={graphModel}
                wide={wide} onWide={setWide} onLibrary={() => {
                  setWide(false); setLibrary(true);
                  requestAnimationFrame(() => document.querySelector<HTMLButtonElement>(".sidebar .drop-zone")?.focus());
                }}
                onRetry={onRetry} />
            </Suspense>
          )}
        </section>
      </main>
    </>
  );
}
