<script setup lang="ts">
/**
 * 【页面名称】Agent 架构图
 * 【页面路径】agent管理->Agent 架构图 /agents/architecture
 * 【页面业务场景描述】查看本次部署的 Agent 架构和各节点职责，进入页面时读取一次。
 */
import { computed, defineAsyncComponent, onBeforeUnmount, onMounted, ref } from "vue";
import { FullScreen, RefreshLeft, ScaleToOriginal } from "@element-plus/icons-vue";
import SectionCard from "@/shared/components/SectionCard.vue";
import { useResource } from "@/shared/composables/useResource";
import { getAgentArchitecture, type AgentArchitecture, type ArchitectureNode } from "./api/agentArchitecture";
import AgentArchitectureChart from "./components/AgentArchitectureChart.vue";

const AgentDetailDrawer = defineAsyncComponent(() => import("./components/AgentDetailDrawer.vue"));
const { data, error, loading, load } = useResource<AgentArchitecture | null>(getAgentArchitecture, null, false);
const container = ref<HTMLElement>();
const chart = ref<InstanceType<typeof AgentArchitectureChart>>();
const selected = ref<ArchitectureNode>();
const expanded = ref(true);
const fullscreen = ref(false);
const count = computed(() => data.value?.nodes.filter(item => item.type !== "capability").length ?? 0);
const generatedAt = computed(() => data.value && new Date(data.value.generated_at).toLocaleString("zh-CN", {
  timeZone: "Asia/Shanghai", hour12: false,
}));

function syncFullscreen() {
  fullscreen.value = document.fullscreenElement === container.value;
}
async function toggleFullscreen() {
  if (document.fullscreenElement === container.value) {
    await document.exitFullscreen();
  } else if (fullscreen.value) {
    fullscreen.value = false;
  } else {
    try {
      await container.value!.requestFullscreen();
    } catch {
      // 浏览器不支持原生全屏时在工作室内放大。
      fullscreen.value = true;
    }
  }
}
function exitExpanded(event: KeyboardEvent) {
  if (event.key === "Escape" && !document.fullscreenElement && !selected.value) fullscreen.value = false;
}
onMounted(() => {
  document.addEventListener("fullscreenchange", syncFullscreen);
  document.addEventListener("keydown", exitExpanded);
  void load();
});
onBeforeUnmount(() => {
  document.removeEventListener("fullscreenchange", syncFullscreen);
  document.removeEventListener("keydown", exitExpanded);
});
</script>

<template>
  <section ref="container" class="workspace-fill agent-architecture" :class="{ fullscreen }" aria-label="Agent 架构图">
    <SectionCard title="Agent 架构图">
      <template v-if="data" #actions>
        <ElSpace wrap>
          <ElCheckbox v-model="expanded">显示执行能力</ElCheckbox>
          <ElButton :icon="RefreshLeft" @click="chart?.reset()">重置视图</ElButton>
          <ElButton :icon="fullscreen ? ScaleToOriginal : FullScreen" @click="toggleFullscreen">
            {{ fullscreen ? "退出全屏" : "全屏" }}
          </ElButton>
        </ElSpace>
      </template>
      <ElSkeleton v-if="loading" :rows="6" animated />
      <ElAlert v-else-if="error" type="error" show-icon :closable="false" :title="error">
        <ElButton link type="primary" @click="load()">重试</ElButton>
      </ElAlert>
      <template v-else-if="data">
        <AgentArchitectureChart ref="chart" :data="data" :expanded="expanded" @select="selected = $event" />
        <ElRow class="toolbar summary" align="middle" justify="space-between">
          <ElSpace wrap :size="16">
            <strong>{{ count }} 个 Agent</strong>
            <span>{{ data.nodes.length - count }} 项能力</span>
            <span>点击节点查看详情，可拖动和缩放</span>
          </ElSpace>
          <span>生成时间（北京） {{ generatedAt }}</span>
        </ElRow>
      </template>
    </SectionCard>
    <AgentDetailDrawer v-if="data && selected" :node="selected" :data="data"
      @close="selected = undefined" @select="selected = $event" />
  </section>
</template>

<style scoped>
.agent-architecture { display: grid; grid-template-rows: minmax(min-content, 1fr); grid-template-columns: minmax(0, 1fr); container-type: inline-size; }
.agent-architecture :deep(.el-card__body) { grid-template-rows: 1fr auto; }
.fullscreen, .agent-architecture:fullscreen {
  position: fixed;
  inset: 0;
  z-index: 100;
  background: var(--el-bg-color-page);
  overflow: auto;
}
.summary { font-size: var(--el-font-size-small); color: var(--el-text-color-regular); }
.summary strong { color: var(--el-color-primary-dark-2); font-size: var(--el-font-size-base); }
@container (width < 650px) {
  .agent-architecture :deep(.el-card) { --el-card-padding: 12px; }
}
</style>
