<script setup lang="ts">
/**
 * 【页面名称】模型概览
 * 【页面路径】暂未接入路由和菜单
 * 【页面业务场景描述】检查项目模型时，找出缺少核心指标或分区字段的模型。
 */

import { computed } from "vue";
import SectionCard from "@/components/SectionCard.vue";
import { useWorkspaceStore } from "@/stores/workspace";

const workspace = useWorkspaceStore();

const scopedModels = computed(() => {
  return workspace.warehouseModels.filter(
    (item) =>
      item.company_name === workspace.activeCompanyName &&
      (!workspace.activeProject || item.project_ids.includes(workspace.activeProject.id)),
  );
});

const layerSummary = computed(() => {
  const counter = new Map<string, number>();
  scopedModels.value.forEach((item) => {
    counter.set(item.layer, (counter.get(item.layer) ?? 0) + 1);
  });
  return Array.from(counter.entries()).sort((left, right) => left[0].localeCompare(right[0], "zh-CN"));
});

// 已发布的模型只要缺少核心指标或分区字段，仍列入待处理清单。
const pendingModels = computed(() => {
  return scopedModels.value.filter((item) => item.status !== "已发布" || !item.core_metric || !item.partition_field);
});

const recentModels = computed(() => {
  return [...scopedModels.value].sort((left, right) => right.updated_at.localeCompare(left.updated_at)).slice(0, 5);
});
</script>

<template>
  <div class="stack">
    <SectionCard title="模型概览">
      <template #actions>
        <ElSpace>
          <ElTag>{{ workspace.activeCompanyName || "-" }}</ElTag>
          <ElTag type="info">{{ workspace.activeProject?.name ?? "未选择项目" }}</ElTag>
        </ElSpace>
      </template>
      <ElRow :gutter="16">
        <ElCol :span="12"><ElStatistic title="模型总数" :value="scopedModels.length" /></ElCol>
        <ElCol :span="12"><ElStatistic title="待补信息" :value="pendingModels.length" /></ElCol>
      </ElRow>
      <ElSpace wrap>
        <strong>分层分布</strong>
        <ElTag v-for="[layer, count] in layerSummary" :key="layer">{{ layer }} · {{ count }}</ElTag>
        <ElText v-if="!layerSummary.length">当前项目下还没有模型。</ElText>
      </ElSpace>
    </SectionCard>
    <SectionCard title="最近更新">
      <ElTable :data="recentModels">
        <ElTableColumn prop="model_name" label="模型" min-width="115" show-overflow-tooltip />
        <ElTableColumn prop="layer" label="分层" min-width="115" show-overflow-tooltip />
        <ElTableColumn prop="subject_domain" label="主题域" min-width="115" show-overflow-tooltip />
        <ElTableColumn prop="status" label="状态" min-width="115" show-overflow-tooltip />
        <ElTableColumn prop="table_name" label="表名" min-width="115" show-overflow-tooltip />
      </ElTable>
    </SectionCard>
    <SectionCard title="待处理模型">
      <ElTable :data="pendingModels.slice(0, 5)">
        <ElTableColumn prop="model_name" label="模型" min-width="115" show-overflow-tooltip />
        <ElTableColumn label="待处理项" min-width="215">
          <template #default="{ row }">
            <ElSpace wrap>
              <ElTag v-if="row.status !== '已发布'">待发布</ElTag>
              <ElTag v-if="!row.core_metric">缺核心指标</ElTag>
              <ElTag v-if="!row.partition_field">缺分区字段</ElTag>
            </ElSpace>
          </template>
        </ElTableColumn>
        <ElTableColumn prop="remark" label="说明" min-width="115" show-overflow-tooltip />
      </ElTable>
    </SectionCard>
  </div>
</template>
