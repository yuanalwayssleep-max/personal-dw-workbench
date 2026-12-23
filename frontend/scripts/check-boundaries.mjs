// 用 Vue 和 TypeScript 解析真实引用，忽略注释及普通字符串中的示例代码。
import { readFileSync, readdirSync } from "node:fs";
import { posix } from "node:path";
import ts from "typescript";
import { parse } from "vue/compiler-sfc";

const files = new Map();
const modules = new Map();
const requestCall = /^(?:api(?:Get|Post|Put|Patch|Delete)(?:Raw|Blob)?|apiEventStream|readEventStream|getItems)$/;
let warnings = 0;

function warn(file, line, message) {
  warnings++;
  console.warn(`[架构提醒] ${file}:${line} ${message}`);
}

function checkBusinessCall(file, tree, node) {
  const name = node.expression.getText(tree);
  const line = tree.getLineAndCharacterOfPosition(node.getStart(tree)).line + 1;
  if (/^(?:(?:window|globalThis)\.)?setInterval$/.test(name)) {
    warn(file, line, "业务轮询请复用 usePolling，界面计时请核对销毁清理");
  }
  const path = node.arguments[0];
  if (!requestCall.test(name) || !path) return;
  const prefix = ts.isTemplateExpression(path) ? path.head.text : ts.isStringLiteralLike(path) ? path.text : "";
  if (/^\/api(?:[/?#]|$)/.test(prefix)) {
    warn(file, line, "请求前缀由 HTTP 客户端添加，请只传资源路径");
  }
}

function checkHeight(file, text, firstLine) {
  for (const match of text.matchAll(/\b100d?vh\s*-/gi)) {
    const line = firstLine + text.slice(0, match.index).split("\n").length - 1;
    warn(file, line, "页面高度请复用 workspace-fill，独立浮层请核对可用空间");
  }
}

function checkLayout(file, descriptor) {
  for (const style of descriptor.styles) {
    const css = style.content.replace(/\/\*[\s\S]*?\*\//g, comment => comment.replace(/[^\n]/g, " "));
    checkHeight(file, css, style.loc.start.line);
  }
  function visit(element) {
    for (const prop of element.props ?? []) {
      const key = prop.arg?.content ?? prop.name;
      const value = prop.exp ?? prop.value;
      if (!value || !["style", "height", "max-height", "min-height"].includes(key)) continue;
      // 独立抽屉限制明细表高度，不参与工作区高度分配。
      if (file === "src/modules/environment/images/DockerImageDetailDrawer.vue" &&
          key === "max-height" && value.content === "compact ? undefined : 'max(220px, calc(100dvh - 460px))'") continue;
      checkHeight(file, value.content, value.loc.start.line);
    }
    for (const child of element.children ?? []) visit(child);
  }
  if (descriptor.template?.ast) visit(descriptor.template.ast);
}

function collect(dir) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const file = posix.join(dir, entry.name);
    if (entry.isDirectory()) collect(file);
    else if (/\.(ts|vue)$/.test(file) && !file.endsWith(".d.ts")) files.set(file, new Set());
  }
}

function checkImport(file, specifier, runtime) {
  if (!specifier.startsWith("@/") && !specifier.startsWith(".")) return;
  const target = specifier.startsWith("@/")
    ? posix.normalize("src/" + specifier.slice(2))
    : posix.join(posix.dirname(file), specifier);
  const [, layer, domain] = file.split("/");
  const [, other, name, internal] = target.split("/");
  if (layer === "modules" &&
      /^src\/app\/stores\/workspace(?:\.ts)?$/.test(target)) {
    console.error(file, "请通过 app/composables 访问工作区");
    process.exitCode = 1;
  }
  const cross = layer === "modules" && other === "modules" && domain !== name;
  if ((layer === "shared" && ["modules", "app"].includes(other)) ||
      (cross && internal) ||
      (layer === "modules" && other === "app" && ["router", "layouts"].includes(name))) {
    console.error(file, "->", specifier);
    process.exitCode = 1;
  }
  const resolved = [target, target + ".ts", target + "/index.ts"].find(path => files.has(path));
  if (resolved) files.get(file).add(resolved);
  if (cross && runtime) {
    if (!modules.has(domain)) modules.set(domain, new Set());
    modules.get(domain).add(name);
  }
}

function scan(file) {
  let source = readFileSync(file, "utf8");
  const business = file.startsWith("src/modules/");
  if (file.endsWith(".vue")) {
    const { descriptor, errors } = parse(source, { filename: file });
    if (errors.length) throw errors[0];
    if (business) checkLayout(file, descriptor);
    // 保留原文件行号，方便从检查输出直接定位到 Vue 脚本。
    const blocks = [descriptor.script, descriptor.scriptSetup].filter(Boolean).sort((a, b) => a.loc.start.offset - b.loc.start.offset);
    let offset = 0;
    source = blocks.map(block => {
      const padding = source.slice(offset, block.loc.start.offset).replace(/[^\n]/g, " ");
      offset = block.loc.end.offset;
      return padding + block.content;
    }).join("");
  }
  const tree = ts.createSourceFile(file, source, ts.ScriptTarget.Latest, false, ts.ScriptKind.TS);
  function visit(node) {
    if (business && ts.isCallExpression(node)) checkBusinessCall(file, tree, node);
    if (ts.isImportDeclaration(node) || ts.isExportDeclaration(node)) {
      const path = node.moduleSpecifier;
      if (!path) return;
      const clause = node.importClause;
      const names = clause?.namedBindings ?? node.exportClause;
      const typeOnly = node.isTypeOnly || clause?.isTypeOnly ||
        (!clause?.name && names?.elements?.length && names.elements.every(item => item.isTypeOnly));
      checkImport(file, path.text, !typeOnly);
    } else if (ts.isCallExpression(node) && node.expression.kind === ts.SyntaxKind.ImportKeyword) {
      const path = node.arguments[0];
      if (path && ts.isStringLiteralLike(path)) checkImport(file, path.text, false);
    } else if (ts.isImportTypeNode(node) && ts.isLiteralTypeNode(node.argument)) {
      checkImport(file, node.argument.literal.text, false);
    }
    ts.forEachChild(node, visit);
  }
  visit(tree);
}

// 类型和懒加载仍要走公开入口，但不会形成静态运行时依赖环。
const checked = new Set();
function checkCycles(name, chain = []) {
  if (chain.includes(name)) {
    console.error("业务模块静态循环依赖", [...chain.slice(chain.indexOf(name)), name].join(" -> "));
    process.exitCode = 1;
    return;
  }
  if (checked.has(name)) return;
  for (const next of modules.get(name) ?? []) checkCycles(next, [...chain, name]);
  checked.add(name);
}

collect("src");
for (const file of files.keys()) scan(file);
if (warnings) console.warn(`共 ${warnings} 条架构提醒，请逐项核对。提醒不影响退出状态。`);
for (const name of modules.keys()) checkCycles(name);

// 区分已登记的未上线组件及其依赖，避免新出现的孤立文件淹没在重复提示中。
const reserved = new Map();
const reachable = new Set();
function mark(file) {
  if (reachable.has(file)) return;
  reachable.add(file);
  for (const next of files.get(file)) mark(next);
}
mark("src/main.ts");
const live = new Set(reachable);
for (const [file, purpose] of reserved) {
  if (!files.has(file) || live.has(file)) {
    console.error("文件已删除或已接入，请移除保留登记", file, purpose);
    process.exitCode = 1;
  } else {
    mark(file);
  }
}
const unused = [...files.keys()].filter(file => !reachable.has(file));
if (unused.length) {
  console.error("未找到入口，请核对引用或登记保留用途", unused);
  process.exitCode = 1;
}
