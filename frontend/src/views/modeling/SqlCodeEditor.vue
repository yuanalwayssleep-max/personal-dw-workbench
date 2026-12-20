<script setup lang="ts">
/**
 * 【页面名称】SQL管理、任务配置
 * 【页面路径】模型开发->SQL管理、任务调度->任务配置
 * 【页面业务场景描述】编辑常用 SQL 或执行任务的查询语句，保留缩进、选区和当前文档的撤销记录。
 */
import { onBeforeUnmount, onMounted, ref, watch } from "vue";
import { Compartment, EditorState } from "@codemirror/state";
import { EditorView, keymap, lineNumbers, highlightActiveLine, highlightActiveLineGutter, placeholder } from "@codemirror/view";
import { defaultKeymap, history, historyKeymap, indentWithTab } from "@codemirror/commands";
import { bracketMatching, HighlightStyle, syntaxHighlighting } from "@codemirror/language";
import { sql, PostgreSQL, MySQL, SQLite, StandardSQL, MSSQL } from "@codemirror/lang-sql";
import { tags } from "@lezer/highlight";

const content = defineModel<string>({ required: true });
const props = defineProps<{ dialect: string }>();
const emit = defineEmits<{ cursor: [line: number, column: number] }>();
const root = ref<HTMLDivElement>();
const language = new Compartment();
let editor: EditorView | undefined;
function sqlLanguage(name: string) {
  const dialect = { postgresql: PostgreSQL, postgres: PostgreSQL, mysql: MySQL, sqlite: SQLite, mssql: MSSQL }[name.toLowerCase()];
  return sql({ dialect: dialect ?? StandardSQL });
}
const colors = HighlightStyle.define([
  { tag: tags.keyword, color: "#7443a9", fontWeight: "600" },
  { tag: tags.string, color: "#9b5912" },
  { tag: tags.number, color: "#075e91" },
  { tag: [tags.typeName, tags.standard(tags.name), tags.function(tags.name)], color: "#14717f" },
  { tag: tags.comment, color: "#6b806d" },
]);

onMounted(() => {
  editor = new EditorView({
    parent: root.value,
    doc: content.value,
    extensions: [
      EditorView.contentAttributes.of({ "aria-label": "SQL 正文", spellcheck: "false" }),
      language.of(sqlLanguage(props.dialect)), syntaxHighlighting(colors), bracketMatching(),
      lineNumbers(), highlightActiveLine(), highlightActiveLineGutter(), history(),
      EditorState.tabSize.of(4), keymap.of([indentWithTab, ...defaultKeymap, ...historyKeymap]),
      placeholder("在这里输入或粘贴 SQL…"),
      EditorView.updateListener.of((update) => {
        if (update.docChanged) content.value = update.state.doc.toString();
        if (update.docChanged || update.selectionSet) {
          const head = update.state.selection.main.head;
          const line = update.state.doc.lineAt(head);
          emit("cursor", line.number, head - line.from + 1);
        }
      }),
    ],
  });
  emit("cursor", 1, 1);
});
watch(() => props.dialect, (value) => editor?.dispatch({ effects: language.reconfigure(sqlLanguage(value)) }));
onBeforeUnmount(() => editor?.destroy());

function selection() {
  if (!editor) return "";
  const { from, to } = editor.state.selection.main;
  return editor.state.sliceDoc(from, to);
}
defineExpose({ selection, focus: () => editor?.focus() });
</script>

<template><div ref="root" class="code-area" /></template>

<style scoped>
.code-area, .code-area :deep(.cm-editor) { height: 100%; min-height: 0; min-width: 0; }
.code-area :deep(.cm-editor) { color: #26384b; font-size: 15px; }
.code-area :deep(.cm-focused) { outline: none; }
.code-area :deep(.cm-scroller) { font-family: Menlo, Consolas, monospace; line-height: 1.85; overflow: auto; }
.code-area :deep(.cm-content) { padding: 16px 0; caret-color: var(--el-color-primary); }
.code-area :deep(.cm-line) { padding: 0 18px; }
.code-area :deep(.cm-gutters) { background: #f7faf6; color: #839385; border-right-color: var(--el-border-color-light); }
.code-area :deep(.cm-lineNumbers .cm-gutterElement) { min-width: 48px; padding: 0 12px; }
.code-area :deep(.cm-activeLine), .code-area :deep(.cm-activeLineGutter) { background: #eff6ec; }
.code-area :deep(.cm-activeLineGutter) { color: var(--el-color-primary); }
</style>
