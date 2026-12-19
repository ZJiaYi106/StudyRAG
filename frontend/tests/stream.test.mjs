import { test } from "node:test";
import { deepStrictEqual } from "node:assert/strict";
import { askQuestionStream } from "../src/api/client.ts";

async function receive(t, data) {
  const saved = Object.getOwnPropertyDescriptor(globalThis, "localStorage");
  Object.defineProperty(globalThis, "localStorage", {
    configurable: true, value: { getItem: () => null },
  });
  t.after(() => {
    if (saved) Object.defineProperty(globalThis, "localStorage", saved);
    else delete globalThis.localStorage;
  });

  // 切在字符、分隔符和 JSON 的任意字节上。
  t.mock.method(globalThis, "fetch", async () => new Response(new ReadableStream({
    start(controller) {
      for (const byte of new TextEncoder().encode(data)) {
        controller.enqueue(Uint8Array.of(byte));
      }
      controller.close();
    },
  })));
  const calls = [];
  await askQuestionStream(
    { question: "题目" },
    ({ step }) => calls.push(step),
    (delta) => calls.push(delta),
    (answer) => calls.push("done-" + answer),
    () => calls.push("error"),
  );
  return calls;
}

test("解析跨字节的中文和 CRLF，完成后不再分发事件", async (t) => {
  const data = [
    'data: {"step":"route"}',
    'data: {"step":"token","content":"答"}',
    'data: {"step":"result","answer":"答案","sources":[]}',
    'data: {"step":"error"}',
    "",
  ].join("\r\n\r\n");
  deepStrictEqual(await receive(t, data), ["route", "答", "done-答案"]);
});

test("生成中途结束时通知界面恢复", async (t) => {
  const data = 'data: {"step":"token","content":"答"}\n\n';
  deepStrictEqual(await receive(t, data), ["答", "error"]);
});

test("明确报错后不再重复触发", async (t) => {
  deepStrictEqual(await receive(t, 'data: {"step":"error"}\n\n'), ["error"]);
});
