/**
 * 【文件说明】验证架构提醒与依赖错误的定位和退出状态。
 * 【上游调用】node --test scripts/check-boundaries.test.mjs
 * 【模块依赖】Node.js 测试工具、check-boundaries.mjs
 * 【应用场景】修改静态扫描规则后在临时项目运行正反例。
 */
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

function check(source, file = "modules/demo/Page.vue") {
  const cwd = mkdtempSync(join(tmpdir(), "frontend-boundaries-"));
  try {
    const page = join(cwd, "src", file);
    mkdirSync(dirname(page), { recursive: true });
    writeFileSync(join(cwd, "src/main.ts"), `import "./${file}"`);
    writeFileSync(page, source);
    return spawnSync(process.execPath, [fileURLToPath(new URL("./check-boundaries.mjs", import.meta.url))],
      { cwd, encoding: "utf8" });
  } finally {
    rmSync(cwd, { recursive: true, force: true });
  }
}

test("Vue 中的提醒保留源文件行号，不阻断检查", () => {
  const result = check([
    '<template><div :max-height="\'calc(100vh - 10px)\'" /></template>',
    '<script setup lang="ts">',
    'window.setInterval(load, 2000)',
    'apiGet(`/api/v1/items/${id}`)',
    '</script>',
    '<style scoped>',
    '.page { height: calc(100dvh - 100px); }',
    '</style>',
  ].join("\n"));
  assert.equal(result.status, 0, result.stderr);
  assert.deepEqual([...result.stderr.matchAll(/Page\.vue:(\d+)/g)].map(m => m[1]).sort(), ["1", "3", "4", "7"]);
});

test("正常路径、示例文本、注释和公共层计时器不提醒", () => {
  for (const result of [
    check(`<template><span>100vh - 12px</span></template>
      <script setup>// setInterval(load)
      apiGet("/api-docs")
      apiPost("/projects")
      const sample = "setInterval(load)"
      </script><style>/* height: calc(100vh - 1px) */</style>`),
    check("setInterval(load, 1000)", "shared/timer.ts"),
  ]) {
    assert.equal(result.status, 0, result.stderr);
    assert.equal(result.stderr, "");
  }
});

test("业务脚本提醒不会掩盖跨模块内部导入错误", () => {
  const result = check('import "@/modules/other/internal"; apiGet("/api/items")', "modules/demo/api.ts");
  assert.equal(result.status, 1);
  assert.match(result.stderr, /请求前缀/);
  assert.match(result.stderr, /other\/internal/);
});
