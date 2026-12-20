/**
 * 【页面名称】需求分析
 * 【页面路径】需求分析
 * 【页面业务场景描述】对比、复制和导出需求文本或已保存的 Markdown 文档。
 */
import { ElMessage } from "element-plus";
import type { RequirementDetail, RequirementNode, RequirementTemplate } from "@/types/requirement";

export function renderSections(template: RequirementTemplate, sections: Record<string, string>) {
  return template.sections.map(({ key, title }) => `## ${title}\n\n${sections[key] ?? ""}`).join("\n\n");
}

export function renderDocument(
  template: RequirementTemplate | undefined,
  node: RequirementNode | null,
  sections: Record<string, string>,
  dirty: boolean,
) {
  // 已提交的正文按当时的模板冻结，不能用新模板重新拼接。
  if (!dirty && node?.current_version && node.status === "completed") {
    return node.current_version.content;
  }
  return template ? `# ${template.output_name}\n\n${renderSections(template, sections)}` : "";
}

export async function copyDocument(content: string) {
  try {
    await navigator.clipboard.writeText(content);
    ElMessage.success("已复制文档");
  } catch {
    ElMessage.warning("剪贴板不可用，请使用导出或手工复制");
  }
}

function documentFileName(title: string, suffix: string) {
  const ending = `-${suffix}.md`;
  const encoder = new TextEncoder();
  // 给文档类型和扩展名留出空间，避免长中文标题超出常见文件系统的 255 字节限制。
  let remaining = 255 - encoder.encode(ending).length;
  let prefix = "";
  for (const char of title.trim().replace(/[\\/:*?"<>|\u0000-\u001f]/g, "_")) {
    remaining -= encoder.encode(char).length;
    if (remaining < 0) break;
    prefix += char;
  }
  return (prefix.trimEnd() || "需求") + ending;
}

function download(content: string, title: string, suffix: string) {
  const url = URL.createObjectURL(new Blob([content], { type: "text/markdown;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = documentFileName(title, suffix);
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function exportDocument(detail: RequirementDetail, node: RequirementNode, name: string, content: string) {
  const completed = node.status === "completed";
  const version = node.current_version ? `提交版本v${node.current_version.version_no}` : "尚未提交";
  const header = `> ${detail.number} · ${detail.title}\n> ${completed ? "已完成" : "未执行完成"} · ${version}`;
  download(`${header}\n\n${content}`, detail.title, `${name}-${completed ? "已完成" : "当前文本"}`);
}

export function exportAll(detail: RequirementDetail, templates: RequirementTemplate[]) {
  const header = `# ${detail.title}\n\n> ${detail.number} · 需求分析完成`;
  const documents = detail.nodes.map(({ node_code, current_version }) => {
    const name = templates.find(item => item.code === node_code)?.output_name;
    return `---\n\n> ${name} · v${current_version?.version_no}\n\n${current_version?.content ?? ""}`;
  });
  download(`${header}\n\n${documents.join("\n\n")}`, detail.title, "需求分析文档合集");
}
