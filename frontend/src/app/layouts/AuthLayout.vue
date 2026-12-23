<script setup lang="ts">
/**
 * 【文件说明】统一账号入口的标题、品牌和表单布局。
 * 【上游调用】App.vue 的登录、注册、忘记密码路由
 * 【模块依赖】SectionCard、Element Plus
 * 【应用场景】在工作区外展示当前入口，不加载业务数据。
 */
import { DataAnalysis } from "@element-plus/icons-vue";
import SectionCard from "@/shared/components/SectionCard.vue";

defineProps<{ title: string }>();
</script>

<template>
  <main class="auth-layout">
    <div class="stack auth-panel">
      <ElRow justify="center" align="middle" class="toolbar brand">
        <ElIcon :size="32"><DataAnalysis /></ElIcon>
        <h1>数仓开发工作室</h1>
      </ElRow>
      <SectionCard :title="title" shadow="never">
        <slot />
      </SectionCard>
    </div>
  </main>
</template>

<style scoped>
.auth-layout {
  min-height: 100dvh;
  box-sizing: border-box;
  display: grid;
  place-items: center;
  padding: 24px 16px;
  background: linear-gradient(150deg, var(--el-bg-color-page), var(--app-gradient-light));
}
.auth-panel {
  width: min(100%, 420px);
  min-width: 0;
  gap: 24px;
  --el-card-padding: clamp(18px, 5vw, 28px);
}
.brand { color: var(--el-color-primary-dark-2); }
.brand h1 { margin: 0; font-size: var(--el-font-size-extra-large); }
.auth-panel :deep(.el-card__header) { font-size: var(--el-font-size-large); padding-block: 18px; }
.auth-panel :deep(.el-button) { width: 100%; }
.auth-panel :deep(.el-form-item) { margin-bottom: 24px; }
.auth-panel :deep(.el-form-item__error) { position: static; line-height: 1.5; }
</style>
