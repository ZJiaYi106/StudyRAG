import { test } from "node:test";
import { deepStrictEqual, equal, ok } from "node:assert/strict";
import { buildNetwork, shortTitle, visibleEdges } from "../src/graph/model.ts";
import { extractMissingGraph, getDocumentGraph, getKnowledgeGraph } from "../src/api/client.ts";

const docs = ["a", "b", "c", "d"].map(id => ({ id, filename: id + ".md" }));
const edges = [
  { source: "a", target: "b", kind: "semantic", score: 0.87 },
  { source: "c", target: "a", kind: "reference", score: null },
  { source: "b", target: "c", kind: "semantic", score: 0.96 },
  { source: "b", target: "d", kind: "semantic", score: 0.70 },
];

test("图谱以最新资料为准，上传立即出现，迟到的关联不会复活已删节点", () => {
  const live = [...docs.slice(1), { id: "e", filename: "新笔记.md" }];
  const network = buildNetwork(live, visibleEdges(live, edges, 70), "a");
  deepStrictEqual(network.points.map(p => p.doc.id), ["b", "c", "d", "e"]);
  equal(network.local, false);
  deepStrictEqual(network.links.map(l => l.edge), edges.slice(2));
  equal(network.points[3].neighbors.size, 0);
  ok(network.points[0].radius > network.points[3].radius);
});

test("相似度筛选保留文档链接，局部图包含双向的一跳邻居", () => {
  deepStrictEqual(visibleEdges(docs, edges, 100), [edges[1]]);
  deepStrictEqual(visibleEdges(docs, edges, 87), edges.slice(0, 3));
  const network = buildNetwork(docs, edges, "a");
  equal(network.local, true);
  deepStrictEqual(network.points.map(p => p.doc.id), ["a", "b", "c"]);
  equal(network.links.length, 3);
  deepStrictEqual(network.points[0].neighbors, new Set(["b", "c"]));
  equal(edges[0].source, "a");
});

test("文件标题去掉扩展名，短标题保留完整，长标题缩略", () => {
  equal(shortTitle("Attention Is All You Need.pdf"), "Attention Is All You Need");
  equal(shortTitle("BERT - Pre-training of Deep Bidirectional Transformers.pdf"), "BERT");
  ok(shortTitle("一份很长的中文资料".repeat(3) + ".md").endsWith("…"));
});

test("图谱通过登录接口获取，切换资料时支持取消进行中的请求", async t => {
  const saved = Object.getOwnPropertyDescriptor(globalThis, "localStorage");
  Object.defineProperty(globalThis, "localStorage", { configurable: true, value: { getItem: () => "test" } });
  t.after(() => {
    if (saved) Object.defineProperty(globalThis, "localStorage", saved);
    else delete globalThis.localStorage;
  });
  const controller = new AbortController();
  t.mock.method(globalThis, "fetch", async (url, options) => {
    equal(url, "/api/documents/graph");
    equal(options.headers.Authorization, "Bearer test");
    equal(options.cache, "no-store");
    equal(options.signal, controller.signal);
    return Response.json({ nodes: docs, edges });
  });
  deepStrictEqual(await getDocumentGraph(controller.signal), { nodes: docs, edges });
});

const citations = docs.map(d => ({ document_id: d.id, location: "第 1 页", excerpt: "原文" }));
const knowledge = {
  sections: citations,
  entries: [
    { id: "t", label: "主题甲", kind: "topic", sources: citations.slice(0, 2) },
    { id: "m", label: "主题乙", kind: "topic", sources: citations.slice(2) },
    { id: "x", label: "概念甲", kind: "concept", sources: citations.slice(0, 3) },
    { id: "y", label: "概念乙", kind: "concept", sources: citations.slice(0, 2) },
  ],
};

test("主题分色、共享概念与共现边都由可见来源决定", () => {
  const net = buildNetwork(docs, edges, null, knowledge);
  equal(net.points.length, 8);
  equal(net.hubs.length, 2);
  equal(net.byId.get("a").tint, net.byId.get("t").tint);
  ok(net.byId.get("a").tint !== net.byId.get("c").tint);
  deepStrictEqual(net.byId.get("x").groups, new Set(["t", "m"]));
  equal(net.links.find(l => l.edge.kind === "shared").support, 2);
  const after = buildNetwork(docs.slice(1), edges, null, knowledge);
  ok(!after.links.some(l => l.edge.kind === "shared"));
  equal(after.byId.get("t").sources.length, 1);
  const rest = buildNetwork(docs.slice(2), edges, "t", knowledge);
  ok(!rest.byId.has("t") && !rest.byId.has("y"));
  ok(!rest.local);
  equal(rest.byId.get("x").sources.length, 1);
});

test("原文位置按需展开，关闭语义和概念层仍保留手动链接", () => {
  const opts = { concepts: false, shared: false, semantic: false, sections: false };
  const net = buildNetwork(docs, edges, "a", knowledge, opts, "a");
  deepStrictEqual(net.points.map(n => n.id).sort(), ["a", "c", "section:a:0", "t"]);
  deepStrictEqual(net.links.map(l => l.edge.kind).sort(), ["belongs", "reference", "section"]);
  equal(net.byId.get("section:a:0").title, "第 1 页");
  ok(!net.byId.has("section:b:0"));
});

test("读取图谱只查询本地结果，只有主动补提取才提交任务", async t => {
  const previous = Object.getOwnPropertyDescriptor(globalThis, "localStorage");
  Object.defineProperty(globalThis, "localStorage", { configurable: true, value: { getItem: () => "demo" } });
  t.after(() => {
    if (previous) Object.defineProperty(globalThis, "localStorage", previous);
    else delete globalThis.localStorage;
  });
  const calls = [];
  t.mock.method(globalThis, "fetch", async (url, options) => {
    equal(options.headers.Authorization, "Bearer demo");
    equal(options.body, undefined);
    calls.push([options.method || "GET", url]);
    return Response.json(options.method === "POST" ? { queued: 0 } : knowledge);
  });
  const { signal } = new AbortController();
  await getKnowledgeGraph(signal);
  await getKnowledgeGraph(signal);
  deepStrictEqual(calls, Array(2).fill(["GET", "/api/documents/graph/knowledge"]));
  deepStrictEqual(await extractMissingGraph(), { queued: 0 });
  deepStrictEqual(calls[2], ["POST", "/api/documents/graph/extract"]);
});

test("十个主题在内嵌图谱中有各自的颜色", () => {
  const files = Array.from({ length: 10 }, (_, i) => ({ id: String(i), filename: i + ".txt" }));
  const entries = files.map(({ id }) => ({ id: "t" + id, label: "主题" + id, kind: "topic", sources: [{ document_id: id }] }));
  const net = buildNetwork(files, [], null, { entries, sections: [] });
  equal(new Set(net.hubs.map(hub => hub.tint)).size, 10);
});
