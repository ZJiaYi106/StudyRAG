import { test } from "node:test";
import { doesNotMatch, match } from "node:assert/strict";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { createServer } from "vite";

test("空引用不显示来源区域，实际引用按返回顺序展示", async (t) => {
  const server = await createServer({
    server: { middlewareMode: true, hmr: false, watch: null, ws: false },
    optimizeDeps: { noDiscovery: true },
    appType: "custom",
    logLevel: "error",
  });
  t.after(() => server.close());
  const { default: MessageBubble } = await server.ssrLoadModule("/src/components/MessageBubble.tsx");
  const render = (answer, sources) => renderToStaticMarkup(
    createElement(MessageBubble, { message: { question: "什么是红楼梦？", answer, sources } }),
  );
  const refusal = render("资料中未找到足够依据来回答这个问题。", []);
  match(refusal, /未找到足够依据/);
  doesNotMatch(refusal, /引用来源|sources-section|source-card/);
  const answer = render("《红楼梦》是古典小说 [1]。", [{ filename: "文学史.pdf", page: 2, excerpt: "小说" }]);
  match(answer, /引用来源 · 1 条/);
  match(answer, /文学史\.pdf/);
  match(answer, /第 2 页/);
});
