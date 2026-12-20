<script setup lang="ts">
/**
 * 【页面名称】工作台
 * 【页面路径】工作台
 * 【页面业务场景描述】安排当天工作时，查看待跟进的问题和优先级，确定处理顺序。
 */

import { computed } from "vue";
import { useRouter } from "vue-router";
import SectionCard from "@/components/SectionCard.vue";
import { useWorkspaceStore } from "@/stores/workspace";

const workspace = useWorkspaceStore();
const router = useRouter();

const currentEnvironment = computed(() => workspace.scopedEnvironments[0]);
const favoriteSqlAssets = computed(() => workspace.scopedSqlAssets.filter((item) => item.is_favorite));
// 高优先级按严重程度统计，包含已解决的问题。待跟进数量另按状态统计。
const highPriorityIncidents = computed(() => workspace.scopedIncidents.filter((item) => item.severity === "high"));
const openIncidents = computed(() =>
  workspace.scopedIncidents.filter((item) => item.status !== "已关闭" && item.status !== "已解决"),
);
const recentAssets = computed(() => workspace.scopedSqlAssets.slice(0, 3));
const recentNotes = computed(() => workspace.scopedNotes.slice(0, 3));
</script>

<template>
  <ElSkeleton v-if="workspace.loading && !workspace.dashboard" animated />
  <div v-else class="stack">
    <SectionCard title="今日焦点">
      <template #actions>
        <ElSpace wrap>
          <ElText>当前主环境</ElText>
          <ElTag v-if="currentEnvironment">
            {{ currentEnvironment.company_name }} · {{ currentEnvironment.environment_name }}
          </ElTag>
          <ElText type="info">
            {{ currentEnvironment ? currentEnvironment.dialect + " · " + currentEnvironment.network_mode : "暂无环境" }}
          </ElText>
        </ElSpace>
      </template>
      <ElRow :gutter="16">
        <ElCol :xs="12" :sm="8" :md="4">
          <ElStatistic title="高优先级问题" :value="highPriorityIncidents.length" />
        </ElCol>
        <ElCol :xs="12" :sm="8" :md="4"><ElStatistic title="待跟进问题" :value="openIncidents.length" /></ElCol>
        <ElCol :xs="12" :sm="8" :md="4">
          <ElStatistic title="可复用 SQL" :value="workspace.scopedSqlAssets.length" />
        </ElCol>
        <ElCol :xs="12" :sm="8" :md="4"><ElStatistic title="收藏 SQL" :value="favoriteSqlAssets.length" /></ElCol>
        <ElCol :xs="12" :sm="8" :md="4"><ElStatistic title="知识笔记" :value="workspace.scopedNotes.length" /></ElCol>
        <ElCol :xs="12" :sm="8" :md="4">
          <ElStatistic title="工作环境" :value="workspace.scopedEnvironments.length" />
        </ElCol>
      </ElRow>
      <ElSpace wrap>
        <ElButton type="primary" @click="router.push({ name: 'cards' })">新建问题卡片</ElButton>
        <ElButton @click="router.push({ name: 'routing' })">进入环境管理</ElButton>
        <ElButton @click="router.push({ name: 'model_catalog' })">进入模型开发</ElButton>
        <ElButton @click="router.push({ name: 'standard' })">进入知识库</ElButton>
      </ElSpace>
    </SectionCard>
    <SectionCard title="今日工作队列">
      <ElTable :data="workspace.scopedIncidents.slice(0, 4)">
        <ElTableColumn prop="title" label="问题" min-width="200" show-overflow-tooltip />
        <ElTableColumn prop="incident_type" label="类型" min-width="115" show-overflow-tooltip />
        <ElTableColumn prop="status" label="状态" min-width="115" show-overflow-tooltip />
        <ElTableColumn label="优先级" width="88">
          <template #default="{ row }">
            <ElTag :type="row.severity === 'high' ? 'danger' : 'info'">
              {{ row.severity === "high" ? "高" : "中" }}
            </ElTag>
          </template>
        </ElTableColumn>
        <ElTableColumn prop="impact_scope" label="影响范围" min-width="180" show-overflow-tooltip />
      </ElTable>
    </SectionCard>
    <ElRow :gutter="16" class="panels">
      <ElCol :lg="12">
        <SectionCard title="常用 SQL 资产">
          <ElTable :data="(favoriteSqlAssets.length ? favoriteSqlAssets : recentAssets).slice(0, 4)">
            <ElTableColumn label="标题" min-width="170" show-overflow-tooltip>
              <template #default="{ row }">
                <ElTag v-if="row.is_favorite" size="small">收藏</ElTag>
                {{ row.title }}
              </template>
            </ElTableColumn>
            <ElTableColumn prop="sql_type" label="类型" min-width="85" show-overflow-tooltip />
            <ElTableColumn prop="dialect" label="方言" min-width="78" show-overflow-tooltip />
            <ElTableColumn prop="status" label="状态" min-width="80" show-overflow-tooltip />
            <ElTableColumn prop="summary" label="说明" min-width="135" show-overflow-tooltip />
          </ElTable>
        </SectionCard>
      </ElCol>
      <ElCol :lg="12">
        <SectionCard title="知识沉淀">
          <ElTable :data="recentNotes">
            <ElTableColumn prop="title" label="标题" min-width="155" show-overflow-tooltip />
            <ElTableColumn prop="note_type" label="类型" min-width="88" show-overflow-tooltip />
            <ElTableColumn prop="source_type" label="来源" min-width="90" show-overflow-tooltip />
            <ElTableColumn prop="summary" label="摘要" min-width="150" show-overflow-tooltip />
          </ElTable>
        </SectionCard>
      </ElCol>
    </ElRow>
    <SectionCard title="多公司工作环境">
      <ElTable :data="workspace.scopedEnvironments">
        <ElTableColumn prop="company_name" label="公司" min-width="115" show-overflow-tooltip />
        <ElTableColumn prop="environment_name" label="环境" min-width="115" show-overflow-tooltip />
        <ElTableColumn prop="dialect" label="方言" min-width="115" show-overflow-tooltip />
        <ElTableColumn prop="network_mode" label="网络模式" min-width="115" show-overflow-tooltip />
        <ElTableColumn prop="timezone" label="时区" min-width="115" show-overflow-tooltip />
        <ElTableColumn prop="description" label="说明" min-width="170" show-overflow-tooltip />
      </ElTable>
    </SectionCard>
    <SectionCard title="首页状态摘要">
      <ElDescriptions :column="2" border>
        <ElDescriptionsItem label="当前环境 ID">
          {{ workspace.dashboard?.current_environment ?? "未选择" }}
        </ElDescriptionsItem>
        <ElDescriptionsItem label="最近 SQL">
          {{ workspace.dashboard?.recent_sql_assets.length ?? 0 }}
        </ElDescriptionsItem>
        <ElDescriptionsItem label="待处理问题">
          {{ workspace.dashboard?.pending_incidents.length ?? 0 }}
        </ElDescriptionsItem>
        <ElDescriptionsItem label="最近笔记">{{ workspace.dashboard?.recent_notes.length ?? 0 }}</ElDescriptionsItem>
      </ElDescriptions>
    </SectionCard>
  </div>
</template>
