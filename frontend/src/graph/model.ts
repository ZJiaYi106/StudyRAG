import type { SimulationNodeDatum } from "d3-force";
import type { DocumentListItem, GraphEdge, GraphSource, KnowledgeGraph } from "../types";

export const defaultForces = { center: 45, repel: 50, link: 45, distance: 125 };
export type Forces = typeof defaultForces;
export const minSimilarity = 70;
export const defaultLayers = { concepts: true, semantic: true, shared: true, sections: false };
export type Layers = typeof defaultLayers;
export const kindLabels = { topic: "主题", document: "资料", concept: "概念", section: "原文片段" };
export type NodeKind = keyof typeof kindLabels;

export interface Point extends SimulationNodeDatum {
  id: string;
  kind: NodeKind;
  label: string;
  title: string;
  doc?: DocumentListItem;
  sources: GraphSource[];
  neighbors: Set<string>;
  groups: Set<string>;
  tint: number;
  radius: number;
}

export const relationNames = {
  belongs: "所属主题", mentions: "提及概念", shared: "共同出现", reference: "文档链接",
  semantic: "内容相似", section: "原文位置",
};
export type Relation = keyof typeof relationNames;
export interface Connection {
  source: Point;
  target: Point;
  edge: { source: string; target: string; kind: Relation; score: number | null };
  support: number;
}

export const pigments = [
  ["#c84959", "#ff8797"], ["#248469", "#50d5a4"], ["#4763a9", "#97afff"],
  ["#bf8122", "#ffc76b"], ["#8c674b", "#e6b290"], ["#257bb0", "#5cc7f7"],
  ["#9363ae", "#d6a5fc"], ["#5b7881", "#a9d4e1"],
  ["#b65083", "#f89fc8"], ["#188c9a", "#62ced7"], ["#758533", "#bfda76"], ["#bd643e", "#ffa47e"],
];
const swatches = ["注意力机制", "检索增强生成", "语义检索", "生成质量评估", "语言模型应用", "长上下文"];

export function shortTitle(filename: string) {
  const name = filename.replace(/\.[^.]+$/, "").split(" - ")[0] || filename;
  let width = 0, label = "";
  for (const ch of name) {
    width += ch.charCodeAt(0) > 255 ? 2 : 1;
    if (width > 25) return label.trimEnd() + "…";
    label += ch;
  }
  return label;
}

export function visibleEdges(docs: DocumentListItem[], edges: GraphEdge[], threshold: number) {
  const ids = new Set(docs.map(doc => doc.id));
  return edges.filter(edge => ids.has(edge.source) && ids.has(edge.target) && edge.source !== edge.target &&
    (edge.kind === "reference" || (edge.score ?? 0) >= threshold / 100));
}

export function buildNetwork(docs: DocumentListItem[], edges: GraphEdge[], localId: string | null,
                             data?: Pick<KnowledgeGraph, "entries" | "sections"> | null,
                             layers: Layers = defaultLayers, expandedDoc: string | null = null) {
  const byId = new Map<string, Point>();
  const connections: Connection[] = [];
  function add(id: string, kind: NodeKind, title: string, label: string, sources: GraphSource[], doc?: DocumentListItem) {
    const point: Point = { id, label, title, kind, sources, doc, neighbors: new Set(), groups: new Set(), tint: -1, radius: 0 };
    byId.set(id, point);
    return point;
  }
  function connect(a: string, b: string, kind: Relation, score: number | null = null, support = 1) {
    const source = byId.get(a), target = byId.get(b);
    if (!source || !target || source === target) return;
    source.neighbors.add(b);
    target.neighbors.add(a);
    connections.push({ source, target, edge: { source: a, target: b, kind, score }, support });
  }
  const sections = new Map<string, GraphSource[]>();
  for (const s of data?.sections ?? []) {
    if (!sections.has(s.document_id)) sections.set(s.document_id, []);
    sections.get(s.document_id)!.push(s);
  }
  for (const doc of docs) {
    add(doc.id, "document", doc.filename, shortTitle(doc.filename), sections.get(doc.id) ?? [], doc);
  }
  for (const edge of edges) {
    if (edge.kind === "reference" || layers.semantic) connect(edge.source, edge.target, edge.kind, edge.score);
  }

  // 所有附加节点必须有当前资料库中仍然有效的来源，删除时无需等下一次网络请求。
  const entries = (data?.entries ?? []).map(entry => ({
    ...entry, sources: entry.sources.filter(s => byId.has(s.document_id)),
  })).filter(e => e.sources.length);
  const topics = entries.filter(e => e.kind === "topic").sort((a, b) => a.label.localeCompare(b.label, "zh"));
  const used = new Set(topics.map(t => swatches.indexOf(t.label)));
  const hubs = topics.map((entry, index) => {
    const hub = add(entry.id, "topic", entry.label, entry.label, entry.sources);
    const color = swatches.indexOf(entry.label);
    const free = pigments.findIndex((_, i) => !used.has(i));
    hub.tint = color >= 0 ? color : free >= 0 ? free : index % pigments.length;
    used.add(hub.tint);
    hub.groups.add(hub.id);
    for (const s of entry.sources) {
      const doc = byId.get(s.document_id)!;
      doc.groups.add(hub.id);
      doc.tint = hub.tint;
      connect(hub.id, doc.id, "belongs");
    }
    return hub;
  });

  const terms = new Map<string, string[]>();
  if (layers.concepts) for (const entry of entries) {
    if (entry.kind !== "concept") continue;
    const term = add(entry.id, "concept", entry.label, entry.label, entry.sources);
    for (const s of entry.sources) {
      const doc = byId.get(s.document_id)!;
      doc.groups.forEach(group => term.groups.add(group));
      connect(doc.id, term.id, "mentions");
      if (!terms.has(doc.id)) terms.set(doc.id, []);
      terms.get(doc.id)!.push(term.id);
    }
  }
  // 两个概念至少在两份资料中共同出现，才画跨概念虚线。
  if (layers.shared) {
    const pairs = new Map<string, { a: string; b: string; count: number }>();
    for (const ids of terms.values()) {
      ids.sort();
      ids.forEach((a, i) => ids.slice(i + 1).forEach(b => {
        const key = JSON.stringify([a, b]);
        const pair = pairs.get(key) ?? { a, b, count: 0 };
        pair.count++;
        pairs.set(key, pair);
      }));
    }
    for (const { a, b, count } of pairs.values()) if (count >= 2) connect(a, b, "shared", null, count);
  }
  for (const doc of docs) {
    if (!layers.sections && doc.id !== expandedDoc) continue;
    const source = byId.get(doc.id)!;
    source.sources.slice(0, layers.sections ? 4 : 10).forEach((s, i) => {
      const part = add("section:" + doc.id + ":" + i, "section", s.location, shortTitle(s.location), [s], doc);
      part.groups = source.groups;
      part.tint = source.tint;
      connect(doc.id, part.id, "section");
    });
  }
  const focus = localId ? byId.get(localId) : null;
  const points = Array.from(byId.values()).filter(p => !focus || p === focus || focus.neighbors.has(p.id));
  for (const point of points) {
    const n = Math.sqrt(point.neighbors.size);
    point.radius = point.kind === "topic" ? 11 + Math.min(6, n * 1.7)
      : point.kind === "document" ? 5.8 + Math.min(5, n * 0.92)
      : point.kind === "concept" ? 3.9 + Math.min(3.3, n * 0.9) : 3.7;
  }
  const visible = new Set(points);
  const links = connections.filter(c => visible.has(c.source) && visible.has(c.target));
  return { points, links, local: !!focus, byId, hubs };
}

export type Network = ReturnType<typeof buildNetwork>;
