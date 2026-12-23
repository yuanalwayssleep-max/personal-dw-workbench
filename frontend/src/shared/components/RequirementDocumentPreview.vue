<script setup lang="ts">
/**
 * 【页面名称】需求分析
 * 【页面路径】需求分析
 * 【页面业务场景描述】安全预览产品、技术方案和验收标准文档，不执行正文中的HTML或脚本。
 */
import { computed } from "vue";
import MarkdownIt from "markdown-it";

const props = defineProps<{ content: string }>();
// 禁用原始HTML；链接协议校验使用markdown-it默认规则，正文不执行HTML或脚本。
const markdown = new MarkdownIt({ html: false, linkify: true, breaks: true });
const rendered = computed(() => markdown.render(props.content));
</script>
<template>
  <article class="document-preview">
    <ElEmpty v-if="!content.trim()" description="文档还没有内容" :image-size="64" />
    <div v-else class="markdown-body" v-html="rendered" />
  </article>
</template>
<style scoped>
.document-preview { min-width: 0; color: var(--el-text-color-primary); font-size: var(--el-font-size-base); line-height: 1.9; overflow-wrap: anywhere; }
.markdown-body :deep(> :first-child) { margin-top: 0; }
.markdown-body :deep(h1) { font-size: 24px; }
.markdown-body :deep(h2) { font-size: 20px; border-bottom: 1px solid var(--el-border-color-light); padding-bottom: 8px; }
.markdown-body :deep(h3), .markdown-body :deep(h4) { font-size: 16px; }
.markdown-body :deep(h1), .markdown-body :deep(h2), .markdown-body :deep(h3), .markdown-body :deep(h4) { margin: 24px 0 12px; line-height: 1.5; }
.markdown-body :deep(p), .markdown-body :deep(ul), .markdown-body :deep(ol) { margin: 10px 0; }
.markdown-body :deep(ul), .markdown-body :deep(ol) { padding-left: 24px; }
.markdown-body :deep(li) { margin: 4px 0; }
.markdown-body :deep(strong) { font-weight: 600; }
.markdown-body :deep(blockquote) { margin: 16px 0; padding: 8px 16px; border-left: 3px solid var(--el-color-primary-light-5); color: var(--el-text-color-regular); background: var(--el-color-primary-light-9); }
.markdown-body :deep(pre) { overflow: auto; padding: 16px; background: var(--el-fill-color-light); border-radius: var(--el-border-radius-base); line-height: 1.6; }
.markdown-body :deep(code) { font-family: ui-monospace, SFMono-Regular, Consolas, monospace; font-size: 0.9em; background: var(--el-fill-color-light); border-radius: 3px; padding: 2px 5px; }
.markdown-body :deep(pre code) { padding: 0; background: transparent; white-space: pre; }
.markdown-body :deep(table) { display: block; max-width: 100%; overflow-x: auto; border-collapse: collapse; font-size: 13px; }
.markdown-body :deep(th), .markdown-body :deep(td) { padding: 9px 12px; border: 1px solid var(--el-border-color-light); text-align: left; min-width: 100px; }
.markdown-body :deep(th) { background: var(--el-fill-color-light); }
.markdown-body :deep(a) { color: var(--el-color-primary); text-decoration: underline; }
.markdown-body :deep(img) { max-width: 100%; height: auto; }
.markdown-body :deep(hr) { margin: 20px 0; border: 0; border-top: 1px solid var(--el-border-color-light); }
</style>
