<script setup lang="ts">
/**
 * 【页面名称】沙箱管理
 * 【页面路径】环境管理->沙箱管理
 * 【页面业务场景描述】查看沙箱信息与已保存的配置，按需读取服务器上的服务状态。
 */
import ResizableTable from "@/shared/components/ResizableTable.vue";
import { computed, ref, watch } from "vue";
import { useLatestRequest } from "@/shared/composables/useLatestRequest";
import { resourceError } from "../api/servers";
import { busy, sandboxes, states, type Sandbox, type Details, type Runtime } from "../api/sandboxes";

const props = defineProps<{ row: Sandbox; pending: boolean }>();
const emit = defineEmits<{ close: []; edit: [detail: Details]; sync: [row: Sandbox] }>();
const visible = ref(true);
const tab = ref("info");
const detail = ref<Details>();
const error = ref("");
const remoteError = ref("");
const loading = ref(false);
const runtime = ref<Runtime[]>([]);
const infoRequest = useLatestRequest();
const statusRequest = useLatestRequest();
const date = (value: string | null) => value ? new Date(value).toLocaleString("zh-CN", { hour12: false }) : "—";
const services = computed(() => (detail.value?.services ?? []).map(s => ({
  ...s, live: runtime.value.find(item => item.serviceName === s.serviceName),
})));
const labels: Record<string, string> = {
  running: "运行中", created: "已创建", missing: "未创建", exited: "已退出", restarting: "重启中", paused: "已暂停",
};
async function load() {
  const signal = infoRequest.start();
  detail.value = undefined;
  error.value = "";
  try {
    const data = await sandboxes.get(props.row.id, signal);
    if (!signal.aborted) detail.value = data;
  } catch (cause) {
    if (!signal.aborted) error.value = resourceError(cause, "读取沙箱详情失败").message;
  }
}
async function refresh() {
  statusRequest.cancel();
  runtime.value = [];
  remoteError.value = "";
  loading.value = false;
  if (!visible.value || tab.value !== "services" || !detail.value || busy(detail.value)) return;
  const signal = statusRequest.start();
  loading.value = true;
  try {
    const result = await sandboxes.services(props.row.id, signal);
    if (!signal.aborted) runtime.value = result.services;
  } catch (cause) {
    if (!signal.aborted) remoteError.value = resourceError(cause, "读取服务状态失败").message;
  } finally {
    if (!signal.aborted) loading.value = false;
  }
}
watch(() => [props.row.id, props.row.updatedAt, props.row.status], load, { immediate: true });
watch([tab, detail, visible], refresh);
</script>

<template>
  <ElDrawer v-model="visible" title="沙箱详情" size="min(760px, 96vw)" append-to-body @closed="emit('close')">
    <ElAlert v-if="error" type="error" :title="error" :closable="false">
      <ElButton link type="primary" @click="load">重试</ElButton>
    </ElAlert>
    <ElSkeleton v-else-if="!detail" animated />
    <ElTabs v-else v-model="tab">
      <ElTabPane name="info" label="基本信息">
        <ElDescriptions border :column="1" class="metadata">
          <ElDescriptionsItem label="沙箱名称">{{ detail.sandboxName }}</ElDescriptionsItem>
          <ElDescriptionsItem label="服务器">{{ detail.serverName }}</ElDescriptionsItem>
          <ElDescriptionsItem label="沙箱状态">
            <ElTag :type="states[detail.status][1]">{{ states[detail.status][0] }}</ElTag>
            <ElText v-if="detail.errorMessage" type="danger"> {{ detail.errorMessage }}</ElText>
          </ElDescriptionsItem>
          <ElDescriptionsItem label="Compose 项目">{{ detail.composeProjectName }}</ElDescriptionsItem>
          <ElDescriptionsItem label="配置文件">{{ detail.composePath }}</ElDescriptionsItem>
          <ElDescriptionsItem label="创建时间">{{ date(detail.createdAt) }}</ElDescriptionsItem>
          <ElDescriptionsItem label="修改时间">{{ date(detail.updatedAt) }}</ElDescriptionsItem>
          <ElDescriptionsItem label="最近启动">{{ date(detail.lastStartedAt) }}</ElDescriptionsItem>
          <ElDescriptionsItem label="最近停止">{{ date(detail.lastStoppedAt) }}</ElDescriptionsItem>
        </ElDescriptions>
      </ElTabPane>
      <ElTabPane name="services" label="服务列表">
        <ElRow justify="space-between" align="middle">
          <ElText>{{ busy(detail) ? "操作完成后读取状态" : "共 " + services.length + " 个服务" }}</ElText>
          <ElButton link type="primary" :disabled="busy(detail)" :loading="loading" @click="refresh">刷新服务状态</ElButton>
        </ElRow>
        <ElAlert v-if="remoteError" type="warning" :title="remoteError" :closable="false" />
        <ResizableTable :data="services" row-key="serviceName">
          <ElTableColumn label="服务名称" min-width="110" prop="serviceName" />
          <ElTableColumn label="镜像" min-width="140" prop="imageName" show-overflow-tooltip />
          <ElTableColumn label="容器名称" min-width="140" show-overflow-tooltip>
            <template #default="{ row: s }">{{ s.live?.containerName || "—" }}</template>
          </ElTableColumn>
          <ElTableColumn label="状态" min-width="110">
            <template #default="{ row: s }">{{ s.live ? labels[s.live.state] || s.live.state : "—" }} {{ s.live?.health }}</template>
          </ElTableColumn>
          <ElTableColumn label="端口映射" min-width="120">
            <template #default="{ row: s }">{{ s.live?.ports || s.ports.join(", ") || "—" }}</template>
          </ElTableColumn>
        </ResizableTable>
      </ElTabPane>
      <ElTabPane name="compose" label="Compose 配置">
        <ElText>{{ detail.composePath }}</ElText>
        <pre>{{ detail.composeContent }}</pre>
      </ElTabPane>
    </ElTabs>
    <template #footer>
      <ElSpace v-if="detail">
        <ElButton :disabled="pending || busy(detail)" @click="emit('sync', detail)">同步状态</ElButton>
        <ElButton v-if="['new','stopped'].includes(detail.status)" type="primary" :disabled="pending"
          @click="emit('edit', detail)">编辑配置</ElButton>
      </ElSpace>
    </template>
  </ElDrawer>
</template>

<style scoped>
.metadata, .el-text { overflow-wrap: anywhere; }
pre { padding: 16px; overflow: auto; background: var(--el-fill-color-light); border-radius: var(--el-border-radius-base); }
</style>
