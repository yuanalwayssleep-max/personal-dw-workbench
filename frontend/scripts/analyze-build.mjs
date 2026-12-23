// 从 Vite 清单递归计算静态依赖，按文件去重，不计入尚未触发的动态导入。
import { readFileSync } from "node:fs";
import { gzipSync } from "node:zlib";

const manifest = JSON.parse(readFileSync("dist/.vite/manifest.json", "utf8"));
const sizes = new Map();
// 当路由块同时向异步子组件导出公共代码时，Rollup 可能只保留块名。
function resolveEntry(source) {
  if (manifest[source]) return source;
  const name = source.split("/").pop().replace(/\.vue$/, "");
  const matches = Object.keys(manifest).filter(key => {
    const chunk = manifest[key];
    return chunk.isDynamicEntry && !chunk.src && chunk.name === name;
  });
  if (matches.length !== 1) throw new Error(`无法唯一定位构建入口 ${source}，请检查最新构建清单`);
  return matches[0];
}

function staticFiles(...entries) {
  const files = new Set();
  function visit(key) {
    const chunk = manifest[key];
    if (!chunk) throw new Error(`构建清单缺少 ${key}，请先运行 npm run build`);
    if (files.has(chunk.file)) return;
    files.add(chunk.file);
    chunk.css?.forEach(file => files.add(file));
    chunk.imports?.forEach(visit);
  }
  entries.map(resolveEntry).forEach(visit);
  return files;
}

function report(label, ...entries) {
  const files = staticFiles(...entries);
  let raw = 0, gzip = 0;
  for (const file of files) {
    if (!sizes.has(file)) {
      const content = readFileSync("dist/" + file);
      sizes.set(file, [content.length, gzipSync(content).length]);
    }
    const [bytes, compressed] = sizes.get(file);
    raw += bytes;
    gzip += compressed;
  }
  return { 入口: label, 文件数: files.size, KB: +(raw / 1000).toFixed(1), "Gzip KB": +(gzip / 1000).toFixed(1) };
}
const entry = "index.html";
// 入口包含所有懒加载路径。反向引用它会让单页变更扩散至未修改的页面。
const dependents = Object.values(manifest).filter(chunk => chunk.imports?.includes(entry));
if (dependents.length) {
  console.error("以下资源反向依赖入口，请检查分包策略", dependents.map(chunk => chunk.file));
  process.exitCode = 1;
}
const shell = "src/app/layouts/AppShell.vue";
// 列表首屏不能间接引入仅在点击后使用的面板。按清单关系检查，不绑定构建哈希或体积阈值。
const pages = [
  ["模型调度日志", "agent/ModelLogPage", ["agent/ModelLogDetail"]],
  ["代码仓库", "projects/CodeRepoManagementPage", []],
  ["系统设置模型管理", "system/ModelManagementPage", ["system/ModelDialog"]],
  ["沙箱管理", "environment/sandboxes/SandboxManagementPage", [
    "environment/sandboxes/SandboxEditorDialog", "environment/sandboxes/SandboxDetailDrawer",
  ]],
  ["开发工作台", "development/pages/DevelopmentWorkbenchPage", [
    "development/execution/DevelopmentExecutionPanel", "development/tasks/DevelopmentTaskDialog",
  ]],
];
const component = path => `src/modules/${path}.vue`;
console.table([
  report("公共入口", entry),
  report("登录", entry, "src/app/layouts/AuthLayout.vue", "src/modules/auth/LoginPage.vue"),
  report("首页", entry, shell, "src/modules/home/WorkbenchPage.vue"),
  ...pages.map(([label, page, panels]) => {
    const roots = [entry, shell, component(page)];
    const initial = staticFiles(...roots);
    for (const panel of panels) {
      const chunk = manifest[resolveEntry(component(panel))];
      if (!chunk.isDynamicEntry || initial.has(chunk.file)) {
        throw new Error(`${label} 应按需加载 ${panel}`);
      }
    }
    return report(label, ...roots);
  }),
]);
console.log("最大的独立资源（按 Gzip 大小排序）");
console.table(Object.values(manifest).map(chunk => chunk.file)
  .filter(file => /\.(js|css)$/.test(file))
  .map(file => ({ file, bytes: gzipSync(readFileSync("dist/" + file)).length }))
  .sort((a, b) => b.bytes - a.bytes).slice(0, 8));
