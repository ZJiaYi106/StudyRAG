import { useEffect, useRef, useState } from "react";
import { downloadOriginal, explainEntry } from "../api/client";
import { kindLabels, pigments, relationNames, type Network, type Point } from "../graph/model";
import Icon from "./Icon";

export function NodeDot({ point, dark }: { point: Point; dark: boolean }) {
  return <i className={"atlas-dot " + point.kind}
    style={{ color: point.tint < 0 ? undefined : pigments[point.tint][+dark] }} />;
}

interface Props {
  network: Network;
  point: Point;
  dark: boolean;
  expanded: boolean;
  onChoose: (id: string) => void;
  onLocal: () => void;
  onExpand: () => void;
}

export default function GraphArticle({ network, point, dark, expanded, onChoose, onLocal, onExpand }: Props) {
  const [waiting, setWaiting] = useState(false);
  const [explanation, setExplanation] = useState("");
  const [error, setError] = useState("");
  const pending = useRef<AbortController | null>(null);
  useEffect(() => () => pending.current?.abort(), []);
  const related = network.links.filter(c => c.source === point || c.target === point)
    .map(c => ({ ...c, other: c.source === point ? c.target : c.source }))
    .sort((a, b) => (b.edge.score ?? 2) - (a.edge.score ?? 2));
  const concepts = new Set<string>();
  for (const s of point.sources) {
    network.byId.get(s.document_id)?.neighbors.forEach(id => {
      const neighbor = network.byId.get(id);
      if (neighbor?.kind === "concept" && id !== point.id) concepts.add(id);
    });
  }
  const entry = point.kind === "topic" || point.kind === "concept";

  async function explain() {
    const request = new AbortController();
    pending.current = request;
    setWaiting(true);
    setError("");
    try {
      const result = await explainEntry(point.id, request.signal);
      if (!request.signal.aborted) setExplanation(result.text);
    } catch (e) {
      if (!request.signal.aborted) setError(e instanceof Error ? e.message : "生成失败");
    } finally {
      if (!request.signal.aborted) setWaiting(false);
    }
  }

  return (
    <article className="atlas-article">
      <div className="atlas-kicker"><NodeDot point={point} dark={dark} />{kindLabels[point.kind]}
        <span>·</span>{entry ? point.sources.length + " 份来源资料" : point.doc?.file_type.toUpperCase()}
      </div>
      <h2>{point.title}</h2>
      {point.kind === "section" && <button className="atlas-link" onClick={() => onChoose(point.doc!.id)}>{point.doc!.filename}</button>}
      {point.kind === "document" && <p>{point.doc!.chunk_count} 个片段 · {new Date(point.doc!.created_at).toLocaleDateString("zh-CN")}</p>}
      <div className="atlas-row">
        {related.length > 0 && <button className="atlas-chip" onClick={onLocal}><Icon name="graph" size={15} />
          {network.local ? "查看全图" : "只看相邻节点"}</button>}
        {entry && !explanation && <button disabled={waiting} className="atlas-chip accent" onClick={explain}
          title="将本词条的最多六段摘录交给已配置的大模型">
          <Icon name="spark" size={15} />{waiting ? "正在解读…" : "AI 解读"}</button>}
        {point.doc && <button className="atlas-chip accent" onClick={() => {
          setError("");
          downloadOriginal(point.doc!).catch(e => setError(e.message));
        }}><Icon name="download" size={15} />下载原文</button>}
      </div>
      {error && <p role="alert" className="upload-error">{error}</p>}
      {entry && <>
        {explanation && <section className="atlas-summary"><h3>AI 解读</h3><p>{explanation}</p></section>}
        {!explanation && <p className="atlas-note">摘录来自本地资料。点击 AI 解读会将最多 6 段摘录发送给已配置的模型。</p>}
        {concepts.size > 0 && <><h3>关联概念</h3><div className="atlas-row">
          {[...concepts].slice(0, 9).map(id =>
            <button className="atlas-chip" key={id} onClick={() => onChoose(id)}>{network.byId.get(id)!.label}</button>)}
        </div></>}
      </>}
      {point.kind === "document" && point.sources.length > 0 &&
        <button className="atlas-link" onClick={onExpand}>{expanded ? "收起原文节点" : "在图中展开原文位置"}</button>}
      {!entry && related.length > 0 && <>
        <h3>直接关联 · {related.length}</h3>
        <div className="atlas-items">
          {related.map(({ edge, other, support }) =>
            <button key={other.id} onClick={() => onChoose(other.id)} title={other.title}>
              <NodeDot point={other} dark={dark} /><span>{other.title}</span>
              <small>{edge.score != null ? "相似 " + Math.round(edge.score * 100) + "%" :
                edge.kind === "shared" ? "共现 " + support : relationNames[edge.kind]}</small>
            </button>)}
        </div>
      </>}
      {point.sources.length > 0 && <h3>{entry ? "来源与摘录" : "原文摘录"}</h3>}
      {point.sources.map((s, i) => (
        <div className="atlas-excerpt" key={s.document_id + i}>
          {entry && <button className="atlas-link" onClick={() => onChoose(s.document_id)}>
            {network.byId.get(s.document_id)?.title}</button>}
          <small>{s.location}</small>
          <p>{s.excerpt}</p>
        </div>
      ))}
    </article>
  );
}
