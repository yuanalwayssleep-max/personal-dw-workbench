<script setup lang="ts">
/**
 * 【页面名称】沙箱管理
 * 【页面路径】环境管理->沙箱管理
 * 【页面业务场景描述】每个 Compose 项目展示一行，按服务器、名称和状态查询并管理启停和销毁。
 */
import ResizableTable from "@/shared/components/ResizableTable.vue";
import { defineAsyncComponent, onMounted, onUnmounted, ref } from "vue";
import { ElMessage, ElMessageBox, ElTableColumn } from "element-plus";
import { Plus, Refresh } from "@element-plus/icons-vue";
import SectionCard from "@/shared/components/SectionCard.vue";
import ManagementFilters from "@/shared/components/entity/ManagementFilters.vue";
import ManagementPagination from "@/shared/components/entity/ManagementPagination.vue";
import { usePagedQuery } from "@/shared/composables/usePagedQuery";
import { useCompactScreen } from "@/shared/composables/useCompactScreen";
import { servers, resourceError, type ServerOption } from "../api/servers";
import { busy, sandboxes, states, type Sandbox, type Details, type Action, type Filters } from "../api/sandboxes";

const Editor = defineAsyncComponent(() => import("./SandboxEditorDialog.vue"));
const Drawer = defineAsyncComponent(() => import("./SandboxDetailDrawer.vue"));
const Column = ElTableColumn<Sandbox>;
const compact = useCompactScreen();
const options = ref<ServerOption[]>([]);
const serverError = ref("");
const selected = ref<Sandbox>();
const editing = ref<{ detail?: Details }>();
const pending = ref(new Map<number, Action>());
let disposed = false;
onUnmounted(() => { disposed = true; });
const { draft, rows, total, page, pageSize, error, loading, search, reset, loadPage } = usePagedQuery<Sandbox, Filters>({
  initial: () => ({ keyword: "" }),
  normalize: value => ({ ...value, keyword: value.keyword.trim() }),
  query: sandboxes.list,
  message: cause => resourceError(cause, "沙箱列表加载失败").message,
  poll: { active: list => list.some(busy), interval: 2500 },
});
const date = (value: string) => new Date(value).toLocaleString("zh-CN", { hour12: false });
async function loadServers() {
  serverError.value = "";
  try {
    const items = await servers.options();
    if (!disposed) options.value = items;
  } catch (cause) {
    if (!disposed) serverError.value = resourceError(cause, "服务器列表加载失败").message;
  }
}
onMounted(loadServers);

function edit(detail: Details) {
  selected.value = undefined;
  editing.value = { detail };
}

function locked(row: Sandbox) {
  return busy(row) || pending.value.has(row.id);
}

async function act(row: Sandbox, action: Action) {
  if (locked(row)) return;
  pending.value.set(row.id, action);
  try {
    if (action === "destroy") {
      const confirmed = await ElMessageBox.confirm(
        `确定要销毁服务器“${row.serverName}”上的沙箱“${row.sandboxName}”吗？此操作不可撤销。沙箱容器将停止并移除，项目网络、工作区、专属数据卷和配置文件将被删除。Docker 镜像会保留。`,
        "确认销毁沙箱",
        {
          type: "warning",
          confirmButtonText: "确认销毁",
          confirmButtonClass: "el-button--danger",
          cancelButtonText: "取消",
          closeOnClickModal: false,
          autofocus: false,
        },
      ).then(() => true, () => false);
      if (!confirmed || disposed) return;
      const current = rows.value.find(item => item.id === row.id);
      if (!current || busy(current) || current.updatedAt !== row.updatedAt) {
        ElMessage.warning("沙箱状态已变化，请重新确认");
        return;
      }
    }
    await sandboxes.act(row.id, action);
    if (!disposed) ElMessage.success({ start: "已提交启动", stop: "已提交停止", destroy: "沙箱已销毁", refresh: "状态已同步" }[action]);
  } catch (cause) {
    if (!disposed) ElMessage.error(resourceError(cause, "操作未确认，请在详情中同步状态").message);
  } finally {
    pending.value.delete(row.id);
    if (!disposed) void loadPage(page.value);
  }
}
</script>

<template>
  <div class="stack">
    <ManagementFilters :disabled="loading" @search="search" @reset="reset">
      <ElFormItem label="沙箱名称"><ElInput v-model="draft.keyword" placeholder="请输入沙箱名称" clearable maxlength="128" /></ElFormItem>
      <ElFormItem label="服务器">
        <ElSelect v-model="draft.serverId" clearable filterable placeholder="全部服务器">
          <ElOption v-for="s in options" :key="s.id" :label="s.name" :value="s.id" />
        </ElSelect>
      </ElFormItem>
      <ElFormItem label="沙箱状态">
        <ElSelect v-model="draft.status" clearable placeholder="全部状态">
          <ElOption v-for="([label], key) in states" :key="key" :label="label" :value="key" />
        </ElSelect>
      </ElFormItem>
    </ManagementFilters>
    <SectionCard title="沙箱列表">
      <template #actions>
        <ElSpace>
          <ElButton :icon="Refresh" aria-label="刷新列表" title="刷新列表" :disabled="loading" @click="loadPage(page); loadServers()" />
          <ElButton type="primary" :icon="Plus" @click="editing = {}">创建沙箱</ElButton>
        </ElSpace>
      </template>
      <ElAlert v-if="serverError" type="warning" :title="serverError" :closable="false">
        <ElButton link @click="loadServers">重试</ElButton>
      </ElAlert>
      <ElAlert v-if="error" type="error" :title="error" :closable="false" />
      <ResizableTable v-else v-loading="loading" :data="rows" row-key="id" stripe empty-text="暂无沙箱">
        <Column label="沙箱名称" min-width="148">
          <template #default="{ row }">
            <span>{{ row.sandboxName }}</span>
            <template v-if="compact">
              <div>{{ row.serverName }}</div>
              <ElTag :type="states[row.status][1]">{{ states[row.status][0] }}</ElTag>
              <div>创建 {{ date(row.createdAt) }}</div><div>修改 {{ date(row.updatedAt) }}</div>
            </template>
            <div v-if="row.errorMessage"><ElText type="danger" size="small">{{ row.errorMessage }}</ElText></div>
          </template>
        </Column>
        <template v-if="!compact">
          <Column prop="serverName" label="服务器名称" min-width="122" show-overflow-tooltip />
          <Column label="沙箱状态" width="100">
            <template #default="{ row }"><ElTag :type="states[row.status][1]">{{ states[row.status][0] }}</ElTag></template>
          </Column>
          <Column label="创建时间" min-width="165"><template #default="{ row }">{{ date(row.createdAt) }}</template></Column>
          <Column label="修改时间" min-width="165"><template #default="{ row }">{{ date(row.updatedAt) }}</template></Column>
        </template>
        <Column label="操作" :resizable="false" fixed="right" :width="compact ? 108 : 200">
          <template #default="{ row }">
            <ElSpace wrap :size="8">
              <ElButton link type="primary" @click="selected = row">详情</ElButton>
              <ElButton link type="success" :disabled="locked(row)" @click="act(row,'start')">启动</ElButton>
              <ElButton link type="warning" :disabled="locked(row)" @click="act(row,'stop')">停止</ElButton>
              <ElButton link type="danger" :disabled="locked(row)" @click="act(row,'destroy')">销毁</ElButton>
            </ElSpace>
          </template>
        </Column>
      </ResizableTable>
      <ElRow class="toolbar" align="middle" justify="space-between">
        <ElText>共 {{ total }} 条</ElText>
        <ManagementPagination :page="page" :page-size="pageSize" :total="total" :disabled="loading" @change="loadPage" />
      </ElRow>
    </SectionCard>
    <Editor v-if="editing" :detail="editing.detail" :servers="options" @close="editing = undefined"
      @saved="editing?.detail ? loadPage(page) : reset()" />
    <Drawer v-if="selected" :row="rows.find(r => r.id === selected?.id) ?? selected" :pending="pending.has(selected.id)"
      @close="selected = undefined" @edit="edit" @sync="act($event, 'refresh')" />
  </div>
</template>
