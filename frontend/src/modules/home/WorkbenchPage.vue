<script setup lang="ts">
/**
 * 【页面名称】首页
 * 【页面路径】首页 /home
 * 【页面业务场景描述】按北京时间查看个人 AI 交互概览、趋势和 Agent 使用排行。
 */
import { computed } from "vue";
import { Refresh } from "@element-plus/icons-vue";
import SectionCard from "@/shared/components/SectionCard.vue";
import AiOverviewCards from "./components/AiOverviewCards.vue";
import AiTrendPanel from "./components/AiTrendPanel.vue";
import AgentRankingTable from "./components/AgentRankingTable.vue";
import { periods } from "./aiOverview";
import { useAiOverview } from "./useAiOverview";

const { period, overview, error, loading, refresh } = useAiOverview();
const metadata = computed(() => overview.value?.metadata);
// 时间戳带时区，按北京时间的自然日判断是否在采集上线前。
function predatesCollection(date: string) {
  return !!metadata.value && Date.parse(date + "T23:59:59.999+08:00") < Date.parse(metadata.value.collection_started_at);
}
const beforeCollection = computed(() => !!metadata.value && predatesCollection(metadata.value.end_date));
const tokenDays = computed(() => {
  const data = overview.value;
  if (!data) return [];
  return data.daily_trend.map(day => predatesCollection(day.date)
    ? { ...day, input_tokens: null, output_tokens: null, total_tokens: null }
    : day);
});
</script>

<template>
  <section class="workspace-fill home-overview stack" aria-label="我的 AI 交互概览" :aria-busy="loading">
    <SectionCard title="AI 交互概览">
      <template #actions>
        <div class="overview-controls">
          <ElSegmented v-model="period" :options="[...periods]" aria-label="统计周期" />
          <ElButton type="primary" :icon="Refresh" :loading="loading" @click="refresh">刷新</ElButton>
        </div>
      </template>
      <ElAlert v-if="error" type="error" :closable="false" show-icon :title="error">
        <ElButton link type="primary" @click="refresh">重试</ElButton>
      </ElAlert>
      <template v-if="overview && metadata">
        <AiOverviewCards :summary="overview.summary" :before-collection="beforeCollection" />
      </template>
      <ElSkeleton v-else-if="loading" :rows="3" animated />
    </SectionCard>
    <template v-if="overview">
      <AgentRankingTable :rows="overview.agent_ranking" :before-collection="beforeCollection" />
      <div class="trends">
        <AiTrendPanel kind="interaction" :days="overview.daily_trend" />
        <AiTrendPanel kind="tokens" :days="tokenDays" />
      </div>
    </template>
  </section>
</template>

<style scoped>
.home-overview {
  container-type: inline-size;
  font-variant-numeric: tabular-nums;
  grid-template-rows: auto auto 1fr;
  gap: clamp(8px, 4dvh - 18px, 16px);
}
.home-overview :deep(.el-card) { --el-card-padding: 18px; min-width: 0; }
.home-overview :deep(.el-card__header strong) { font-size: var(--el-font-size-medium); }
.overview-controls, .scope { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; }
.scope { justify-content: space-between; color: var(--el-text-color-regular); font-size: var(--el-font-size-small); gap: 6px; }
.coverage { padding-top: 12px; border-top: 1px solid var(--el-border-color-light); }
.trends { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: inherit; }
@container (width > 760px) {
  .home-overview :deep(.el-card__header),
  .home-overview :deep(.el-card__body) { padding-block: clamp(6px, 4dvh - 20px, 18px); }
  .trends :deep(.el-card__body) { align-content: stretch; }
}
@container (max-width: 760px) {
  .trends { grid-template-columns: minmax(0, 1fr); }
  .home-overview :deep(.el-card) { --el-card-padding: 14px; }
}
@container (max-width: 540px) {
  .overview-controls { display: contents; }
  .overview-controls :deep(.el-segmented) { order: 1; flex: 1 0 100%; min-width: 0; }
  .overview-controls :deep(.el-segmented__item) { padding-inline: 2px; font-size: var(--el-font-size-small); }
}
</style>
