<script setup lang="ts">
/**
 * 【页面名称】问题卡片
 * 【页面路径】问题溯源->问题卡片
 * 【页面业务场景描述】发现数据异常或任务失败时，登记问题并跟踪处理状态。
 */

import IncidentForm from "./components/IncidentForm.vue";
import SectionCard from "@/components/SectionCard.vue";
import { useWorkspaceStore } from "@/stores/workspace";

// 问题清单按可用环境筛选。项目未绑定环境时，范围扩展到当前公司的全部环境。
const workspace = useWorkspaceStore();
</script>
<template>
  <ElSkeleton v-if="workspace.loading && !workspace.scopedIncidents.length" animated />
  <ElRow v-else :gutter="16" class="panels">
    <ElCol :lg="9">
      <SectionCard title="问题卡片">
        <IncidentForm :default-environment-id="workspace.defaultEnvironmentId" @created="workspace.loadAll()" />
      </SectionCard>
    </ElCol>
    <ElCol :lg="15">
      <SectionCard title="问题清单">
        <ElTable :data="workspace.scopedIncidents">
          <ElTableColumn prop="title" label="问题标题" min-width="180" show-overflow-tooltip />
          <ElTableColumn prop="status" label="状态" min-width="86" show-overflow-tooltip />
          <ElTableColumn prop="environment_id" label="环境" min-width="70" show-overflow-tooltip />
          <ElTableColumn label="优先级" width="88">
            <template #default="{ row }">
              <ElTag :type="row.severity === 'high' ? 'danger' : 'info'">
                {{ row.severity === "high" ? "高" : "中" }}
              </ElTag>
            </template>
          </ElTableColumn>
          <ElTableColumn prop="incident_type" label="类型" min-width="115" show-overflow-tooltip />
          <ElTableColumn prop="impact_scope" label="影响范围" min-width="155" show-overflow-tooltip />
        </ElTable>
      </SectionCard>
    </ElCol>
  </ElRow>
</template>
