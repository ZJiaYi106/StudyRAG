import { useCallback, useEffect, useEffectEvent, useMemo, useRef, useState } from "react";
import { extractMissingGraph, getKnowledgeGraph } from "../api/client";
import {
  buildNetwork, defaultForces, defaultLayers, kindLabels, minSimilarity, visibleEdges,
  type Forces, type Layers, type Point,
} from "../graph/model";
import type { Layout } from "../graph/layout";
import type { DocumentListItem, KnowledgeGraph } from "../types";
import GraphCanvas from "./GraphCanvas";
import GraphArticle, { NodeDot } from "./GraphArticle";
import Icon from "./Icon";
import type { Theme } from "./ThemeToggle";
import "../styles/graph.css";

interface Props {
  docs: DocumentListItem[];
  loading: boolean;
  error: string | null;
  theme: Theme;
  model?: string | null;
  locate: { id: string } | null;
  wide: boolean;
  onWide: (value: boolean) => void;
  onLibrary: () => void;
  onRetry: () => void;
}

const controls: { key: keyof Forces; name: string; min: number; max: number }[] = [
  { key: "center", name: "向心力", min: 0, max: 100 },
  { key: "repel", name: "排斥力", min: 0, max: 100 },
  { key: "link", name: "连线拉力", min: 0, max: 100 },
  { key: "distance", name: "连线长度", min: 50, max: 240 },
];
const layerNames: Record<keyof Layers, string> = {
  concepts: "知识概念", shared: "概念共现", semantic: "文档相似", sections: "各资料前 4 个原文位置",
};
const drawers = { settings: "图谱控制", wiki: "知识百科", detail: "节点详情" };
type Drawer = keyof typeof drawers;

function TopicStrip({ hubs, dark, cluster, filter }: {
  hubs: Point[]; dark: boolean; cluster: string | null; filter: (id: string | null) => void;
}) {
  const strip = useRef<HTMLElement>(null);
  const [sides, setSides] = useState({ left: false, right: false });
  useEffect(() => {
    const bar = strip.current!;
    const sync = () => setSides({ left: bar.scrollLeft > 1, right: bar.scrollWidth - bar.clientWidth - bar.scrollLeft > 1 });
    const observer = new ResizeObserver(sync);
    observer.observe(bar);
    bar.addEventListener("scroll", sync);
    sync();
    return () => { observer.disconnect(); bar.removeEventListener("scroll", sync); };
  }, [hubs]);
  function move(direction: number) {
    const bar = strip.current!;
    bar.scrollBy({ left: direction * bar.clientWidth * .7, behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth" });
  }
  return <div className="atlas-glass atlas-strip">
    <nav ref={strip} className="atlas-themes" aria-label="按主题查看">
      <button aria-pressed={!cluster} onClick={() => { filter(null); strip.current?.scrollTo({ left: 0 }); }}>
        <Icon name="spark" size={15} />全部</button>
      {hubs.map(p => <button key={p.id} onClick={e => {
        filter(p.id);
        e.currentTarget.scrollIntoView({ inline: "nearest", block: "nearest" });
      }} aria-pressed={cluster === p.id}>
        <NodeDot point={p} dark={dark} />{p.label}<span>{p.sources.length}</span>
      </button>)}
    </nav>
    {sides.left && <button className="atlas-prev" aria-label="前面的主题" onClick={() => move(-1)}><Icon name="down" size={16} /></button>}
    {sides.right && <button className="atlas-next" aria-label="后面的主题" onClick={() => move(1)}><Icon name="down" size={16} /></button>}
  </div>;
}

export default function GraphPanel({ docs, loading, error, theme, model, locate, wide, onWide, onLibrary, onRetry }: Props) {
  const [data, setData] = useState<KnowledgeGraph | null>(null);
  const [busy, setBusy] = useState(true);
  const [problem, setProblem] = useState("");
  const [retry, setRetry] = useState(0);
  const [submitting, setSubmitting] = useState(false);
  const [extractError, setExtractError] = useState("");
  const [drawer, setDrawer] = useState<Drawer | null>(null);
  const [selectedId, setSelected] = useState<string | null>(null);
  const [cluster, setCluster] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [local, setLocal] = useState(false);
  const [expanded, setExpanded] = useState<string | null>(null);
  const [layers, setLayers] = useState(defaultLayers);
  const [labels, setLabels] = useState(true);
  const [forces, setForces] = useState(defaultForces);
  const [threshold, setThreshold] = useState(minSimilarity);
  const [animate, setAnimate] = useState(() => !matchMedia("(prefers-reduced-motion: reduce)").matches);
  const layout = useRef<Layout | null>(null);
  const search = useRef<HTMLInputElement>(null);
  const dark = theme === "dark";
  const localId = local ? selectedId : null;
  const network = useMemo(() => buildNetwork(docs, visibleEdges(docs, data?.edges ?? [], threshold),
    localId, data, layers, expanded), [docs, data, threshold, localId, layers, expanded]);
  const selected = network.byId.get(selectedId ?? "");
  const term = query.trim().toLowerCase();
  const results = useMemo(() => term ? [...network.byId.values()].filter(p =>
    p.title.toLowerCase().includes(term)) : [], [term, network]);
  const matches = useMemo(() => term ? new Set(results.map(p => p.id)) : null, [results, term]);
  const show = { selected: selected?.id ?? null, cluster, matches, labels, animate, dark };
  const entries = [...network.byId.values()].filter(p => p.kind === "topic" || p.kind === "concept")
    .sort((a, b) => b.sources.length - a.sources.length || a.title.localeCompare(b.title, "zh"));
  const hubs = useMemo(() => [...network.hubs].sort((a, b) => b.sources.length - a.sources.length), [network]);
  const count = docs.length + " 份资料 · " + network.points.length + " 节点 · " + network.links.length + " 连线";
  const extracted = new Set(data?.nodes.filter(d => d.graph_status === "ready").map(d => d.id));
  const pending = docs.filter(d => d.graph_status === "pending" && !extracted.has(d.id)).length;
  const ready = docs.filter(d => d.graph_status === "ready" || extracted.has(d.id)).length;
  const missing = docs.length - pending - ready;

  async function fillMissing() {
    setSubmitting(true);
    setExtractError("");
    try {
      await extractMissingGraph();
      onRetry();
    } catch (e) {
      setExtractError(e instanceof Error ? e.message : "提交失败，请稍后重试");
    } finally {
      setSubmitting(false);
    }
  }

  useEffect(() => {
    setProblem("");
    if (!docs.length) { setData(null); setBusy(false); return; }
    const controller = new AbortController();
    setBusy(true);
    getKnowledgeGraph(controller.signal)
      .then(graph => { if (!controller.signal.aborted) setData(graph); })
      .catch(err => { if (!controller.signal.aborted) setProblem(err.message); })
      .finally(() => { if (!controller.signal.aborted) setBusy(false); });
    return () => controller.abort();
  }, [docs, retry]);

  useEffect(() => {
    if (selectedId && !selected) {
      setSelected(null); setLocal(false);
      if (drawer === "detail") setDrawer(null);
    }
    if (cluster && !network.byId.has(cluster)) setCluster(null);
    if (expanded && !network.byId.has(expanded)) setExpanded(null);
  }, [cluster, drawer, expanded, network, selected, selectedId]);

  const choose = useCallback((id: string | null) => {
    setQuery(""); setCluster(null);
    if (id && id === selectedId) layout.current?.center(id);
    setSelected(id);
    if (!id) setLocal(false);
    setDrawer(id ? "detail" : null);
  }, [selectedId]);
  const focusDocument = useEffectEvent((id: string) => choose(id));
  useEffect(() => { if (locate) focusDocument(locate.id); }, [locate]);
  function toggle(next: Drawer) {
    setSelected(null); setLocal(false); setQuery(""); setCluster(null);
    if (next === "wiki" && !layers.concepts) setLayers({ ...layers, concepts: true });
    setDrawer(drawer === next ? null : next);
  }
  function filter(id: string | null) {
    choose(null);
    setCluster(id === cluster ? null : id);
    if (!id) layout.current?.fit();
  }
  useEffect(() => {
    const close = (e: KeyboardEvent) => {
      if (!search.current?.getClientRects().length) return;
      if (e.key === "Escape") {
        if (query) setQuery("");
        else if (drawer || cluster) choose(null);
        else if (wide) onWide(false);
      } else if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault(); search.current?.focus();
      }
    };
    window.addEventListener("keydown", close);
    return () => window.removeEventListener("keydown", close);
  }, [query, drawer, cluster, wide, onWide, choose]);

  function nodeList(items: Point[]) {
    return <div className="atlas-items">{items.map(p =>
      <button key={p.id} onClick={() => choose(p.id)} title={p.title}>
        <NodeDot point={p} dark={dark} /><span>{p.title}</span>
        <small>{p.kind === "document" || p.kind === "section" ? kindLabels[p.kind] : p.sources.length + " 份资料"}</small>
      </button>)}</div>;
  }
  return (
    <section className="atlas" aria-label="知识图谱">
      {docs.length > 0 && (data || problem) && (
        <GraphCanvas network={network} forces={forces} layout={layout} display={show} onSelect={choose} />
      )}
      <div className="atlas-top">
        <div className="atlas-glass atlas-find">
          <div className="atlas-lookup">
            <label><Icon name="search" size={16} />
              <input ref={search} placeholder="查找资料或概念" aria-label="查找资料或概念" value={query}
                onChange={e => { setQuery(e.target.value); setDrawer(null); setSelected(null); setLocal(false); setCluster(null); }}
                onKeyDown={e => { if (e.key === "Enter" && results[0]) { choose(results[0].id); search.current?.blur(); } }} />
              {query && <button aria-label="清空搜索" onClick={() => setQuery("")}><Icon name="close" size={14} /></button>}
            </label>
            {term && <div className="atlas-glass atlas-results">{results.length ? nodeList(results)
              : <p>没有匹配的节点</p>}</div>}
          </div>
          <span className="atlas-count" data-pending={pending > 0 || undefined} aria-live="polite">
            {pending ? pending + " 份提取中…" : network.points.length + " 节点 · " + network.links.length + " 连线"}
          </span>
        </div>
        <div className="atlas-glass atlas-tools">
          <button className="atlas-book" onClick={() => toggle("wiki")} aria-label="知识百科" title="知识百科"
            aria-pressed={drawer === "wiki"}><Icon name="book" size={16} /><span>知识百科</span></button>
          <button onClick={() => toggle("settings")} aria-label="图谱控制" title="图谱控制" aria-pressed={drawer === "settings"}>
            <Icon name="sliders" size={18} /><span>图谱控制</span></button>
          <button className="atlas-wide" onClick={() => onWide(!wide)} aria-pressed={wide}
            title={wide ? "展开资料库" : "收起资料库"} aria-label={wide ? "展开资料库" : "收起资料库"}>
            <Icon name={wide ? "collapse" : "expand"} size={17} /></button>
        </div>
      </div>

      {!docs.length && !loading && !error && !drawer && <div className="atlas-empty">
        <Icon name="network" size={48} /><h2>从第一份资料开始</h2>
        <p>上传文档，自动生成资料、主题和概念之间的关联。</p>
        <button className="liquid primary" onClick={onLibrary}>添加资料</button>
      </div>}
      {(problem || error || busy || loading) && <div className="atlas-glass atlas-status" role="status">
        {problem || error ? <>更新失败 <button className="atlas-link" onClick={() => {
          if (error) onRetry();
          if (problem) setRetry(v => v + 1);
        }}>重试</button></> : <><span className="spinner" />正在整理资料与概念</>}
      </div>}

      <div className="atlas-bottom">
        {hubs.length > 0 && <TopicStrip hubs={hubs} dark={dark} cluster={cluster} filter={filter} />}
        <div className="atlas-glass atlas-zoom">
          <button aria-label={animate ? "暂停动效" : "开启动效"} title={animate ? "暂停动效" : "开启动效"}
            onClick={() => setAnimate(!animate)}><Icon name={animate ? "pause" : "play"} size={16} /></button>
          <i className="atlas-sep" />
          <button aria-label="缩小" title="缩小" onClick={() => layout.current?.scale(.8)}><Icon name="minus" size={17} /></button>
          <button aria-label="放大" title="放大" onClick={() => layout.current?.scale(1.25)}><Icon name="plus" size={17} /></button>
          <button aria-label="适应画布" title="适应画布" onClick={() => layout.current?.fit()}><Icon name="center" size={16} /></button>
        </div>
      </div>

      {drawer && <aside className="atlas-glass atlas-drawer" aria-label={drawers[drawer]}>
        <header>
          <strong>{drawers[drawer]}{drawer === "wiki" && " · " + entries.length}</strong>
          <button aria-label="关闭面板" onClick={() => choose(null)}><Icon name="close" size={17} /></button>
        </header>
        <div className="atlas-scroll" key={selected?.id ?? drawer}>
          {drawer === "detail" && selected && <GraphArticle network={network} point={selected} dark={dark}
            key={selected.id + selected.sources.map(s => s.document_id).join(",")} expanded={expanded === selected.id}
            onLocal={() => setLocal(!local)} onChoose={choose}
            onExpand={() => setExpanded(expanded === selected.id ? null : selected.id)} />}
          {drawer === "wiki" && <>
            <p className="atlas-note">从主题或概念进入，查看相关资料和原文摘录。</p>
            {(["topic", "concept"] as const).map(kind => {
              const list = entries.filter(p => p.kind === kind);
              return list.length ? <section key={kind}><h3>{kindLabels[kind]} · {list.length}</h3>{nodeList(list)}</section> : null;
            })}
            {!entries.length && <p>当前资料尚未提取到可展示的词条。</p>}
          </>}
          {drawer === "settings" && <div className="atlas-settings">
            <p className="atlas-note">{count}</p>
            <h3>AI 主题与概念{model && " · " + model}</h3>
            <p className="atlas-note" role="status">已提取 {ready} / {docs.length} 份
              {pending > 0 && " · 处理中 " + pending + " 份"}{missing > 0 && " · 本地分类 " + missing + " 份"}</p>
            {missing > 0 && model && <>
              <p className="atlas-note">仅将未提取或失败资料的标题、抽样片段交给已配置的模型。</p>
              <button className="atlas-chip accent" disabled={submitting} onClick={fillMissing}>
                {submitting ? "正在提交…" : "补提取 " + missing + " 份"}</button>
            </>}
            {extractError && <p className="upload-error" role="alert">{extractError}</p>}
            <h3>显示图层</h3>
            {(Object.keys(layerNames) as (keyof Layers)[]).map(key => <label key={key}>
              <input type="checkbox" checked={layers[key]} disabled={key === "shared" && !layers.concepts}
                onChange={() => { setLayers({ ...layers, [key]: !layers[key] }); if (key === "sections") setExpanded(null); }} />
              {layerNames[key]}
            </label>)}
            <label><input type="checkbox" checked={labels} onChange={() => setLabels(!labels)} />资料与概念名称</label>
            <h3>力导向布局</h3>
            {controls.map(({ key, name, min, max }) => <label key={key} className="atlas-range">
              {name}<input type="range" aria-label={name} min={min} max={max} value={forces[key]}
                onChange={e => setForces({ ...forces, [key]: Number(e.target.value) })} /><output>{forces[key]}</output>
            </label>)}
            <label className="atlas-range">最低相似度<input type="range" aria-label="最低相似度" min={minSimilarity}
              max="100" value={threshold} disabled={!layers.semantic} onChange={e => setThreshold(Number(e.target.value))} />
              <output>{threshold}%</output></label>
            <button className="atlas-chip" onClick={() => {
              setThreshold(minSimilarity); setLayers(defaultLayers); setExpanded(null);
              setForces(defaultForces); setLabels(true); layout.current?.fit();
            }}>恢复默认</button>
            <h3>如何读图</h3>
            <p className="atlas-note">大圆代表主题，实心点代表资料，空心圆代表概念。彩色实线表示归属，灰线连接内容相似的文档。</p>
            <p className="atlas-note">紫色虚线表示原文提及或文档链接，点线连接在至少两份资料中共同出现的概念。拖动节点可以观察相邻关系。</p>
          </div>}
        </div>
      </aside>}
    </section>
  );
}
