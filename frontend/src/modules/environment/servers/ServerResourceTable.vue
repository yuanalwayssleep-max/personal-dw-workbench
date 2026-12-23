<script setup lang="ts">
/**
 * 【页面名称】服务器管理
 * 【页面路径】环境管理->服务器管理
 * 【页面业务场景描述】筛选和维护执行服务器，测试服务器连接。
 */
import ResizableTable from "@/shared/components/ResizableTable.vue";
import ManagementPagination from "@/shared/components/entity/ManagementPagination.vue";
import { computed } from "vue";
import { ElTableColumn } from "element-plus";
import { Refresh } from "@element-plus/icons-vue";
import type { ExecutionServer } from "@/modules/environment/api/servers";
import SectionCard from "@/shared/components/SectionCard.vue";
import ManagementFilters from "@/shared/components/entity/ManagementFilters.vue";
import { useCompactScreen } from "@/shared/composables/useCompactScreen";
import ServerResourceDialog from "./ServerResourceDialog.vue";
import { useServerResources } from "./useServerResources";
import { useServerConnectionTest } from "./useServerConnectionTest";

const { state, busy, emptyText, loadPage, search, reset, refresh, saved, remove } = useServerResources();
const compact = useCompactScreen();
const { isTesting, testConnection } = useServerConnectionTest();
const Column = ElTableColumn<ExecutionServer>;
const dateTime = new Intl.DateTimeFormat("zh-CN", {
  year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false,
});
const filtered = computed(() => !!state.filter.keyword || state.filter.status != null);

function address(row: ExecutionServer) {
  const host = row.host.includes(":") && !row.host.startsWith("[") ? "[" + row.host + "]" : row.host;
  return host + ":" + row.port;
}
function edit(row?: ExecutionServer) {
  state.editor = { row };
}
</script>

<template>
  <div class="stack">
    <ManagementFilters :disabled="busy" @search="search" @reset="reset">
      <ElFormItem label="服务器名称">
        <ElInput v-model="state.draft.keyword" placeholder="请输入服务器名称" clearable maxlength="64" />
      </ElFormItem>
      <ElFormItem label="状态">
        <ElSelect v-model="state.draft.status" placeholder="全部状态" clearable>
          <ElOption label="启用" :value="1" />
          <ElOption label="停用" :value="0" />
        </ElSelect>
      </ElFormItem>
    </ManagementFilters>

    <SectionCard title="服务器列表">
      <template #actions>
        <ElSpace>
          <ElButton :icon="Refresh" aria-label="刷新" title="刷新" :disabled="busy" @click="refresh" />
          <ElButton type="primary" :disabled="busy" @click="edit()">新增服务器</ElButton>
        </ElSpace>
      </template>
      <ElAlert v-if="state.error" type="error" :title="state.error" show-icon :closable="false">
        <ElButton link type="primary" :disabled="busy" @click="refresh">重试</ElButton>
      </ElAlert>
      <ResizableTable v-if="!state.error" v-loading="state.loading" :data="state.rows" :empty-text="emptyText" row-key="id" stripe>
        <Column v-if="compact" label="服务器信息">
          <template #default="{ row }">
            <strong>{{ row.name }}</strong>
            <div>云服务商 {{ row.cloudProvider ?? "—" }}</div>
            <div>{{ address(row) }}</div>
            <ElText type="info" size="small">{{ dateTime.format(new Date(row.updatedAt)) }}</ElText>
          </template>
        </Column>
        <template v-else>
          <Column prop="name" label="服务器名称" min-width="148" show-overflow-tooltip />
          <Column prop="cloudProvider" label="云服务商" width="116">
            <template #default="{ row }">{{ row.cloudProvider ?? "—" }}</template>
          </Column>
          <Column label="主机地址及端口" min-width="178" show-overflow-tooltip>
            <template #default="{ row }">{{ address(row) }}</template>
          </Column>
          <Column label="更新时间" width="184">
            <template #default="{ row }">{{ dateTime.format(new Date(row.updatedAt)) }}</template>
          </Column>
        </template>
        <Column label="操作" :resizable="false" :width="compact ? 80 : 180" fixed="right">
          <template #default="{ row }">
            <ElSpace :direction="compact ? 'vertical' : 'horizontal'">
              <ElButton link type="primary" :disabled="busy" @click="edit(row)">编辑</ElButton>
              <ElButton class="connection-test" link type="primary" :disabled="busy || isTesting(row.id)"
                @click="testConnection(row.id)">{{ isTesting(row.id) ? "测试中" : "测试" }}</ElButton>
              <ElButton link type="danger" :disabled="busy" @click="remove(row)">删除</ElButton>
            </ElSpace>
          </template>
        </Column>
      </ResizableTable>
      <ElRow v-if="!state.error" class="toolbar" align="middle" justify="space-between">
        <ElText>共 {{ state.total }} 条</ElText>
        <ManagementPagination :page="state.page" :page-size="state.pageSize" :total="state.total"
          :disabled="busy" @change="loadPage" />
      </ElRow>
    </SectionCard>
    <ServerResourceDialog v-if="state.editor" :row="state.editor.row" :rows="state.rows"
      :partial-list="filtered || state.total > state.rows.length"
      @saved="saved" @close="state.editor = undefined" />
  </div>
</template>

<style scoped>
.connection-test { min-width: 3.5em; }
.workbench--compact .el-card { --el-card-padding: 10px; }
.workbench--compact .el-table :deep(.cell) { overflow-wrap: anywhere; }
</style>
