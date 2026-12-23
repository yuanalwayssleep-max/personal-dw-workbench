<script setup lang="ts">
/**
 * 【页面名称】模型调度日志
 * 【页面路径】agent管理->模型调度日志 /settings/model-logs
 * 【页面业务场景描述】筛选 Agent 的模型调用记录，查看耗时、Token 用量和脱敏输入输出。
 */
import ResizableTable from "@/shared/components/ResizableTable.vue";
import { defineAsyncComponent, ref, shallowRef } from "vue";
import { ElTableColumn } from "element-plus";
import SectionCard from "@/shared/components/SectionCard.vue";
import ManagementFilters from "@/shared/components/entity/ManagementFilters.vue";
import ManagementPagination from "@/shared/components/entity/ManagementPagination.vue";
import { usePagedQuery } from "@/shared/composables/usePagedQuery";
import { requestErrorMessage } from "@/shared/http/client";
import { listLogs, type CallRow, type LogFilters, type LogOptions } from "./api/modelLog";

const Detail = defineAsyncComponent(() => import("./ModelLogDetail.vue"));
const Column = ElTableColumn<CallRow>;
const statuses = {
  succeeded: ["成功", "success"], failed: ["失败", "danger"],
  cancelled: ["已取消", "info"], running: ["执行中", "warning"],
} as const;
const selected = ref("");
const options = shallowRef<LogOptions>({ entries: {}, nodes: {}, stages: {}, agents: {} });
const { draft, rows, page, total, pageSize, loading, error, search, reset, loadPage } = usePagedQuery<CallRow, LogFilters>({
  initial: () => ({
    entry_type: "", business_node: "", call_stage: "", agent: "", model: "", status: "", request_id: "", start: null, end: null,
  }),
  normalize: values => ({
    ...values, model: values.model.trim(), request_id: values.request_id.trim(),
    start: values.start && new Date(values.start), end: values.end && new Date(values.end),
  }),
  async query(filter, page, size, signal) {
    const result = await listLogs(filter, page, size, signal);
    if (!signal.aborted) options.value = result.options;
    return result;
  },
  message: cause => requestErrorMessage(cause, "日志查询失败，请重试"),
});
</script>

<template>
  <div class="stack">
    <ManagementFilters :loading="loading" @search="search" @reset="reset">
      <ElFormItem label="业务入口">
        <ElSelect v-model="draft.entry_type" clearable placeholder="全部入口">
          <ElOption v-for="(label, code) in options.entries" :key="code" :value="code" :label="label" />
        </ElSelect>
      </ElFormItem>
      <ElFormItem label="业务节点">
        <ElSelect v-model="draft.business_node" clearable placeholder="全部节点">
          <ElOption v-for="(label, code) in options.nodes" :key="code" :value="code" :label="label" />
        </ElSelect>
      </ElFormItem>
      <ElFormItem label="调用阶段">
        <ElSelect v-model="draft.call_stage" clearable placeholder="全部阶段">
          <ElOption v-for="(label, code) in options.stages" :key="code" :value="code" :label="label" />
        </ElSelect>
      </ElFormItem>
      <ElFormItem label="Agent">
        <ElSelect v-model="draft.agent" clearable placeholder="全部 Agent">
          <ElOption v-for="(label, code) in options.agents" :key="code" :value="code" :label="label" />
        </ElSelect>
      </ElFormItem>
      <ElFormItem label="模型名称"><ElInput v-model="draft.model" clearable maxlength="128" placeholder="请输入模型名称" /></ElFormItem>
      <ElFormItem label="调用状态">
        <ElSelect v-model="draft.status" clearable placeholder="全部状态">
          <ElOption v-for="(item, code) in statuses" :key="code" :value="code" :label="item[0]" />
        </ElSelect>
      </ElFormItem>
      <ElFormItem label="调用 ID"><ElInput v-model="draft.request_id" clearable maxlength="36" placeholder="请输入完整调用 ID" /></ElFormItem>
      <ElFormItem label="开始时间"><ElDatePicker v-model="draft.start" type="datetime" placeholder="起始时间" /></ElFormItem>
      <ElFormItem label="结束时间"><ElDatePicker v-model="draft.end" type="datetime" placeholder="截止时间（不含）" /></ElFormItem>
    </ManagementFilters>
    <SectionCard title="模型调度日志">
      <ElAlert v-if="error" :title="error" type="error" :closable="false" show-icon>
        <ElButton link type="primary" @click="loadPage(page)">重试</ElButton>
      </ElAlert>
      <ResizableTable v-else v-loading="loading" :data="rows" row-key="request_id" empty-text="暂无匹配的调用记录">
        <Column prop="request_id" label="调用ID" min-width="154" show-overflow-tooltip />
        <Column prop="agent_name" label="Agent名称" min-width="124" show-overflow-tooltip />
        <Column prop="entry_name" label="业务入口" width="104" />
        <Column prop="business_node_name" label="业务节点" width="122" />
        <Column prop="call_stage_name" label="调用阶段" width="134" />
        <Column prop="model_name" label="模型" min-width="144" show-overflow-tooltip />
        <Column label="状态" width="92">
          <template #default="{ row }"><ElTag :type="statuses[row.status][1]">{{ statuses[row.status][0] }}</ElTag></template>
        </Column>
        <Column label="耗时" width="95" align="right">
          <template #default="{ row }">{{ row.duration_ms == null ? "—" : row.duration_ms < 1000 ? row.duration_ms + "ms" : (row.duration_ms / 1000).toFixed(2) + "s" }}</template>
        </Column>
        <Column label="输入Token" width="152" align="right">
          <template #default="{ row }">{{ row.input_tokens ?? "—" }}</template>
        </Column>
        <Column label="输出Token" width="152" align="right">
          <template #default="{ row }">{{ row.output_tokens ?? "—" }}</template>
        </Column>
        <Column label="调用时间" width="176">
          <template #default="{ row }">{{ new Date(row.started_at).toLocaleString("zh-CN", { hour12: false }) }}</template>
        </Column>
        <Column label="操作" :resizable="false" width="72" align="center">
          <template #default="{ row }"><ElButton link type="primary" @click="selected = row.request_id">详情</ElButton></template>
        </Column>
      </ResizableTable>
      <ElRow class="toolbar" align="middle" justify="space-between">
        <ElText>共 {{ total }} 条</ElText>
        <ManagementPagination :page="page" :page-size="pageSize" :total="total" :disabled="loading" @change="loadPage" />
      </ElRow>
    </SectionCard>
    <Detail v-if="selected" :key="selected" :id="selected" @close="selected = ''" />
  </div>
</template>
