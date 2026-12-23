/**
 * 【文件说明】首次渲染时加载编辑器和文档预览，复用已解析组件。
 * 【上游调用】SQL 管理、需求分析、开发执行面板
 * 【模块依赖】Vue 异步组件
 * 【应用场景】避免进入列表或查看执行日志时提前下载解析器。
 */
import { defineAsyncComponent } from "vue";

export const SqlCodeEditor = defineAsyncComponent(() => import("./SqlCodeEditor.vue"));
export const RequirementDocumentPreview = defineAsyncComponent(() => import("./RequirementDocumentPreview.vue"));
