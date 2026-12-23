<script setup lang="ts">
/**
 * 【页面名称】模型管理
 * 【页面路径】系统设置->模型管理 /settings/llm-models
 * 【页面业务场景描述】按名称、厂商和测试状态查找大语言模型，维护配置并手动测试已保存的连接。
 */
import ResizableTable from "@/shared/components/ResizableTable.vue";
import { computed, defineAsyncComponent, shallowRef } from "vue";
import { ElTableColumn } from "element-plus";
import { Plus, Refresh } from "@element-plus/icons-vue";
import SectionCard from "@/shared/components/SectionCard.vue";
import ManagementFilters from "@/shared/components/entity/ManagementFilters.vue";
import ManagementPagination from "@/shared/components/entity/ManagementPagination.vue";
import { useCompactScreen } from "@/shared/composables/useCompactScreen";
import type { ModelRecord, ModelStatus } from "./api/model";
import { useModelManagement } from "./useModelManagement";

const ModelDialog = defineAsyncComponent(() => import("./ModelDialog.vue"));
const Column = ElTableColumn<ModelRecord>;
const compact = useCompactScreen();
const editor = shallowRef<{ row?: ModelRecord }>();
const {
  canManage, draft, filter, loading, error, rows, page, pageSize, total, search, reset, loadPage,
  deleting, saved, remove, test, isTesting,
} = useModelManagement();
const filtered = computed(() => !!(filter.value.model_name || filter.value.provider || filter.value.status));
const statuses = {
  untested: { label: "未测试", type: "info" },
  available: { label: "正常", type: "success" },
  unavailable: { label: "异常", type: "danger" },
} as const satisfies Record<ModelStatus, { label: string; type: string }>;
const time = new Intl.DateTimeFormat("zh-CN", {
  month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false,
});
function formatTime(value: string | null) {
  return value && Number.isFinite(Date.parse(value)) ? time.format(new Date(value)).replace("/", "-") : "—";
}
function testInfo(row: ModelRecord) {
  if (row.status === "untested") return "尚未测试此配置";
  const reason = row.last_test_error ? "，" + row.last_test_error : "";
  return "最近测试 " + formatTime(row.last_test_at) + reason;
}
function onSaved(connectionChanged: boolean) {
  saved(editor.value?.row, connectionChanged);
  editor.value = undefined;
}
</script>

<template>
  <div class="stack">
    <ManagementFilters :disabled="deleting !== undefined" :loading="loading" @search="search" @reset="reset">
      <ElFormItem label="模型名称">
        <ElInput v-model="draft.model_name" clearable placeholder="请输入模型名称" maxlength="128" />
      </ElFormItem>
      <ElFormItem label="模型厂商">
        <ElInput v-model="draft.provider" clearable placeholder="请输入模型厂商" maxlength="128" />
      </ElFormItem>
      <ElFormItem label="状态">
        <ElSelect v-model="draft.status" placeholder="全部">
          <ElOption label="全部" value="" />
          <ElOption v-for="(option, value) in statuses" :key="value" :label="option.label" :value="value" />
        </ElSelect>
      </ElFormItem>
    </ManagementFilters>

    <SectionCard title="模型列表">
      <template #actions>
        <ElSpace>
          <ElButton :icon="Refresh" aria-label="刷新" title="刷新" :disabled="loading || deleting !== undefined"
            @click="loadPage(page)" />
          <ElButton v-if="canManage" type="primary" :icon="Plus" :disabled="deleting !== undefined"
            @click="editor = {}">新增模型</ElButton>
        </ElSpace>
      </template>
      <ElText v-if="canManage" type="info" size="small">
        点击「测试」可能消耗少量 Token。保存配置不会更换 Agent 使用的模型。
      </ElText>
      <ElAlert v-if="error" :title="error" type="error" :closable="false" show-icon>
        <ElButton link type="primary" @click="loadPage(page)">重试</ElButton>
      </ElAlert>
      <template v-if="!error || rows.length">
        <ResizableTable v-loading="loading" :data="rows" row-key="id" stripe
          :empty-text="filtered ? '未找到匹配的模型' : '暂无模型配置'">
          <template v-if="!compact">
            <Column prop="model_name" label="模型名称" min-width="122" show-overflow-tooltip />
            <Column prop="base_url" label="Base URL" min-width="202" show-overflow-tooltip />
            <Column prop="provider" label="模型厂商" min-width="96" show-overflow-tooltip />
          </template>
          <Column :label="compact ? '模型信息' : '状态'" :width="compact ? undefined : 88">
            <template #default="{ row }">
              <template v-if="compact">
                <strong>{{ row.model_name }}</strong>
                <div>{{ row.provider }}</div>
                <div>{{ row.base_url }}</div>
              </template>
              <ElTooltip :content="testInfo(row)" placement="top" :disabled="compact" :show-after="200">
                <ElTag :type="statuses[row.status].type" :tabindex="compact ? undefined : 0">
                  {{ statuses[row.status].label }}
                </ElTag>
              </ElTooltip>
              <template v-if="compact">
                <div v-if="row.status !== 'untested'">
                  <ElText size="small" :type="row.status === 'unavailable' ? 'danger' : 'info'">{{ testInfo(row) }}</ElText>
                </div>
                <div>备注 {{ row.remark || "—" }}</div>
                <div><ElText size="small" type="info">创建时间 {{ formatTime(row.created_at) }}</ElText></div>
                <div><ElText size="small" type="info">更新时间 {{ formatTime(row.updated_at) }}</ElText></div>
              </template>
            </template>
          </Column>
          <template v-if="!compact">
            <Column label="备注" min-width="96" show-overflow-tooltip>
              <template #default="{ row }">{{ row.remark || "—" }}</template>
            </Column>
            <Column label="创建时间" width="114">
              <template #default="{ row }">{{ formatTime(row.created_at) }}</template>
            </Column>
            <Column label="更新时间" width="114">
              <template #default="{ row }">{{ formatTime(row.updated_at) }}</template>
            </Column>
          </template>
          <Column v-if="canManage" label="操作" :resizable="false" :width="compact ? 80 : 158" fixed="right">
            <template #default="{ row }">
              <ElSpace :direction="compact ? 'vertical' : 'horizontal'">
                <ElButton link type="primary" :disabled="deleting === row.id" @click="editor = { row }">编辑</ElButton>
                <ElButton link type="danger" :disabled="deleting !== undefined" @click="remove(row)">删除</ElButton>
                <ElButton link type="primary" :loading="isTesting(row.id)" :disabled="deleting === row.id"
                  @click="test(row)">测试</ElButton>
              </ElSpace>
            </template>
          </Column>
        </ResizableTable>
        <ElRow class="toolbar" align="middle" justify="space-between">
          <ElText>共 {{ total }} 条</ElText>
          <ManagementPagination :page="page" :page-size="pageSize" :total="total"
            :disabled="loading || deleting !== undefined" @change="loadPage" />
        </ElRow>
      </template>
    </SectionCard>
    <ModelDialog v-if="canManage && editor" :row="editor.row" @saved="onSaved" @close="editor = undefined" />
  </div>
</template>

<style scoped>
.workbench--compact .el-card { --el-card-padding: 10px; }
.workbench--compact .el-table :deep(.cell) { overflow-wrap: anywhere; }
</style>
