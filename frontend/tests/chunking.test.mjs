import { test } from "node:test";
import { deepStrictEqual, equal, match, ok } from "node:assert/strict";
import { strategies, strategyKeys, uploadSettings } from "../src/chunkStrategies.ts";
import { uploadDocument } from "../src/api/client.ts";

test("七种策略均有选用依据、适用范围和有效预设", () => {
  deepStrictEqual([...strategyKeys].sort(), [
    "character", "parent_child", "recursive", "semantic", "sliding_window", "structure", "token",
  ]);
  for (const name of strategyKeys) {
    const guide = strategies[name];
    for (const key of ["method", "example", "benefit", "drawback", "fits", "avoid", "tip"]) {
      ok(guide[key].length > 8, name + "." + key);
    }
    equal(guide.overview.length, 4);
    const { options, error } = uploadSettings(name, {});
    equal(error, undefined);
    equal(options.chunkStrategy, name);
    ok(options.chunkSize > options.chunkOverlap);
  }
});

test("阻止无效块长、重叠和语义阈值", () => {
  for (const size of ["49", "8001", "3.5", "无效"]) {
    match(uploadSettings("recursive", { chunkSize: size }).error, /大小/);
  }
  match(uploadSettings("sliding_window", { chunkOverlap: "600" }).error, /重叠/);
  match(uploadSettings("parent_child", { parentSize: "400" }).error, /父块大小/);
  match(uploadSettings("parent_child", { parentOverlap: "1500" }).error, /父块重叠/);
  match(uploadSettings("semantic", { semanticThreshold: "1.01" }).error, /切分阈值/);
});

test("上传参数按策略隔离，保留显式零值", async (t) => {
  const saved = Object.getOwnPropertyDescriptor(globalThis, "localStorage");
  Object.defineProperty(globalThis, "localStorage", { configurable: true, value: { getItem: () => null } });
  t.after(() => {
    if (saved) Object.defineProperty(globalThis, "localStorage", saved);
    else delete globalThis.localStorage;
  });
  const calls = [];
  t.mock.method(globalThis, "fetch", async (url, init) => {
    equal(init.method, "POST");
    equal(init.body.get("file").name, "notes.txt");
    calls.push(Object.fromEntries(new URL(url, "http://localhost").searchParams));
    return Response.json({});
  });
  const draft = { parentSize: "1200", parentOverlap: "0", semanticThreshold: "0", chunkOverlap: "0" };
  for (const name of ["parent_child", "semantic", "token"]) {
    await uploadDocument(new File(["课程笔记"], "notes.txt"), uploadSettings(name, draft).options);
  }
  deepStrictEqual(calls, [
    { chunk_strategy: "parent_child", chunk_size: "400", chunk_overlap: "0", parent_size: "1200", parent_overlap: "0" },
    { chunk_strategy: "semantic", chunk_size: "1000", chunk_overlap: "0", semantic_threshold: "0" },
    { chunk_strategy: "token", chunk_size: "512", chunk_overlap: "0" },
  ]);
});
