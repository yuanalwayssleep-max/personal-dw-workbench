<script setup lang="ts">
/**
 * 【页面名称】Docker 镜像管理
 * 【页面路径】环境管理->Docker 镜像管理
 * 【页面业务场景描述】查询镜像、查看层明细、跟踪拉取进度或删除指定镜像标签。
 */
import ResizableTable from "@/shared/components/ResizableTable.vue";
import ManagementPagination from "@/shared/components/entity/ManagementPagination.vue";
import { computed, onMounted, onUnmounted, reactive, ref, watch } from "vue";
import { isAxiosError } from "axios";
import { useAuthStore } from "@/app/stores/auth";
import { requestErrorMessage } from "@/shared/http/client";
import { ElMessage, ElMessageBox, ElTableColumn } from "element-plus";
import { Clock, Download, Loading, Refresh, Warning } from "@element-plus/icons-vue";
import { dockerImages, imagePageSize, type DockerImage, type ImageFilter, type ImagePreset, type ImageServer } from "@/modules/environment/api/dockerImages";
import SectionCard from "@/shared/components/SectionCard.vue";
import ManagementFilters from "@/shared/components/entity/ManagementFilters.vue";
import { useCompactScreen } from "@/shared/composables/useCompactScreen";
import { useDockerImagePullStore } from "./dockerImagePulls";
import { confirmDelete } from "@/shared/utils/confirmDelete";
import DockerImageDetailDrawer from "./DockerImageDetailDrawer.vue";
import DockerImagePullDialog from "./DockerImagePullDialog.vue";
import DockerImagePullResult from "./DockerImagePullResult.vue";
import { formatSize, formatTime, imageRows, pullStatus, type ImageRow } from "./dockerImageDisplay";
import { useDockerImagePage } from "./useDockerImagePage";

const Column = ElTableColumn<ImageRow>;
const auth = useAuthStore();
const syncing = ref(false);
const pulls = useDockerImagePullStore();
const historyOpen = ref(false);
const compact = useCompactScreen();
const servers = ref<ImageServer[]>([]);
const serverError = ref("");
const serversLoading = ref(false);
const presets = ref<ImagePreset[]>([]);
const presetsLoading = ref(false);
const presetError = ref("");
const deleting = reactive(new Map<number, number>());
let disposed = false;
const draft = ref<ImageFilter>({ keyword: "" });
const applied = ref<ImageFilter>({ keyword: "" });
const pullOpen = ref(false);
const selected = ref<DockerImage & { imageId: string }>();
const { rows, total, page, loading, error, loadPage, refresh } = useDockerImagePage(
  (target, signal) => dockerImages.list(applied.value, target, signal),
);
const displayRows = computed(() => imageRows(rows.value, pulls.tasks, applied.value, page.value));
const extraCount = computed(() => displayRows.value.length - rows.value.length);

async function syncCatalog() {
  const user = auth.user;
  const server = servers.value.find(item => item.id === applied.value.serverId);
  if (!user || !server || syncing.value || !auth.can("image.update")) return;
  const current = () => !disposed && user === auth.user && applied.value.serverId === server.id;
  syncing.value = true;
  try {
    const confirmed = await ElMessageBox.confirm(
      `将按服务器「${server.name}」的实际镜像更新清单，清除失效的本地记录。不会删除服务器镜像。`,
      "同步镜像", { confirmButtonText: "同步", cancelButtonText: "取消" },
    ).then(() => true, () => false);
    if (!confirmed || !current() || !auth.can("image.update")) return;
    const result = await dockerImages.sync(server.id);
    if (!current()) return;
    ElMessage.success(`已同步 ${result.count} 条镜像标签`);
    await loadPage(1);
  } catch (cause) {
    if (!current() || (isAxiosError(cause) && [401, 403].includes(cause.response?.status ?? 0))) return;
    ElMessage.error(requestErrorMessage(cause, "未确认同步结果，请刷新清单后核对"));
  } finally {
    if (!disposed) syncing.value = false;
  }
}

function refreshAll() {
  refresh();
  void pulls.refresh();
}

function submitted(serverId: number) {
  // 新提交的任务要在首页可见，避免原有筛选把它排除。
  if (applied.value.keyword || applied.value.imageName || (applied.value.serverId != null && applied.value.serverId !== serverId)) {
    draft.value = { serverId, keyword: "" };
    search();
  } else if (page.value !== 1) void loadPage(1);
}

watch(() => pulls.catalogVersion, () => loadPage(page.value));

async function loadServers() {
  serversLoading.value = true;
  serverError.value = "";
  try {
    servers.value = await dockerImages.servers();
    if (!servers.value.length) serverError.value = "暂无服务器，请先在服务器管理中新增服务器";
  } catch {
    serverError.value = "服务器加载失败，请重试";
  } finally {
    serversLoading.value = false;
  }
}

async function loadPresets() {
  presetsLoading.value = true;
  presetError.value = "";
  try {
    presets.value = await dockerImages.presets();
    if (!presets.value.length) presetError.value = "暂无可用的镜像预设";
  } catch {
    presetError.value = "镜像预设加载失败，请重试";
  } finally {
    presetsLoading.value = false;
  }
}

function search() {
  applied.value = { ...draft.value, keyword: draft.value.keyword.trim() };
  void loadPage(1);
}

function reset() {
  draft.value = { keyword: "" };
  search();
}

function showDetails(row: DockerImage) {
  const imageId = row.imageId?.trim();
  if (imageId) selected.value = { ...row, imageId };
}

function canDelete(row: ImageRow) {
  return !syncing.value && !loading.value && !deleting.has(row.serverId) && !!row.id && !!row.imageId?.trim() &&
    row.pull?.status !== "queued" && row.pull?.status !== "running";
}

async function removeImage(row: ImageRow) {
  const { id, imageId, serverId, serverName, repository, tag } = row;
  if (!canDelete(row) || !id || !imageId) return;
  const confirmed = await confirmDelete(`确认从服务器「${serverName}」删除镜像「${repository}:${tag}」？`);
  if (!confirmed || disposed || syncing.value || deleting.has(serverId)) return;
  deleting.set(serverId, id);
  try {
    await dockerImages.remove(id, imageId);
    if (disposed) return;
    ElMessage.success("镜像删除成功");
  } catch (cause) {
    if (disposed) return;
    const status = isAxiosError(cause) ? cause.response?.status : undefined;
    if (status === 401 || status === 403) return;
    if (isAxiosError(cause) && !cause.response) ElMessage.warning("未收到删除结果，请核对服务器镜像后再操作");
    else ElMessage.error(cause instanceof Error ? cause.message : "镜像删除失败");
    if (status !== 404) return;
  } finally {
    deleting.delete(serverId);
  }
  const lastRow = rows.value.length === 1 && rows.value[0].id === id;
  await loadPage(lastRow && page.value > 1 ? page.value - 1 : page.value);
}

onMounted(() => {
  void loadServers();
  void loadPresets();
  void pulls.refresh();
});
onUnmounted(() => { disposed = true; });
</script>

<template>
  <div class="stack docker-images">
    <ManagementFilters :disabled="loading" @search="search" @reset="reset">
      <ElFormItem label="服务器">
        <ElSelect v-model="draft.serverId" placeholder="全部服务器" filterable clearable :loading="serversLoading">
          <ElOption v-for="server in servers" :key="server.id" :value="server.id" :label="server.name" />
        </ElSelect>
      </ElFormItem>
      <ElFormItem label="关键字">
        <ElInput v-model="draft.keyword" placeholder="仓库、Tag 或镜像 ID" clearable :maxlength="512" />
      </ElFormItem>
      <ElFormItem label="镜像名称">
        <ElSelect v-model="draft.imageName" placeholder="全部镜像" clearable filterable :loading="presetsLoading">
          <ElOption v-for="image in presets" :key="image.key" :value="image.key" :label="image.label" />
        </ElSelect>
      </ElFormItem>
    </ManagementFilters>

    <SectionCard title="镜像列表">
      <template #actions>
        <ElSpace wrap :size="compact ? 4 : 8">
          <ElButton :icon="Refresh" title="刷新" aria-label="刷新" :disabled="loading" @click="refreshAll" />
          <ElButton v-if="auth.can('image.update')" :loading="syncing"
            :disabled="loading || !applied.serverId || draft.serverId !== applied.serverId || deleting.size > 0"
            title="选择服务器并查询后，同步该服务器的镜像清单" @click="syncCatalog">同步镜像</ElButton>
          <ElButton v-if="compact" :icon="Clock" title="拉取记录" aria-label="拉取记录" @click="historyOpen = true" />
          <ElButton v-else :icon="Clock" @click="historyOpen = true">拉取记录</ElButton>
          <ElButton type="primary" :icon="Download" :disabled="!servers.length || !presets.length"
            aria-label="镜像拉取" @click="pullOpen = true">{{ compact ? "拉取" : "镜像拉取" }}</ElButton>
        </ElSpace>
      </template>
      <ElAlert v-if="serverError" :title="serverError" type="warning" show-icon :closable="false">
        <ElButton link type="primary" @click="loadServers">重新加载</ElButton>
      </ElAlert>
      <ElAlert v-if="presetError" :title="presetError" type="warning" show-icon :closable="false">
        <ElButton link type="primary" @click="loadPresets">重新加载</ElButton>
      </ElAlert>
      <ElAlert v-if="pulls.error" :title="pulls.error" type="warning" show-icon :closable="false">
        <ElButton link type="primary" @click="pulls.refresh()">重试</ElButton>
      </ElAlert>
      <ElAlert v-if="error" title="镜像列表加载失败" type="error" show-icon :closable="false">
        <ElButton link type="primary" @click="refresh">重试</ElButton>
      </ElAlert>
      <template v-else>
        <ResizableTable v-loading="loading" :data="displayRows" stripe
          :empty-text="applied.keyword || applied.serverId || applied.imageName ? '未找到匹配的镜像' : '暂无镜像'">
          <Column v-if="compact" label="镜像信息">
            <template #default="{ row }">
              <strong class="multiline">{{ row.imageName }}<span v-if="row.tag">:{{ row.tag }}</span></strong>
              <div class="multiline">{{ row.serverName }}<span v-if="row.size != null"> · {{ formatSize(row.size) }}</span></div>
              <ElText v-if="row.createTime" type="info" size="small">{{ formatTime(row.createTime) }}</ElText>
            </template>
          </Column>
          <template v-else>
            <Column prop="imageName" label="镜像名称" min-width="144" show-overflow-tooltip />
            <Column prop="tag" label="Tag" min-width="114" show-overflow-tooltip />
            <Column prop="serverName" label="服务器" min-width="132" show-overflow-tooltip />
          </template>
          <Column label="状态" :width="compact ? 102 : 116" align="center">
            <template #default="{ row }">
              <ElTooltip :disabled="!row.pull?.message && !row.pull?.syncWarning" placement="top"
                :content="row.pull?.syncWarning || row.pull?.message" :trigger="['hover', 'click', 'focus']">
                <ElTag :type="row.pull?.syncWarning ? 'warning' : pullStatus[row.pull?.status ?? 'success'].type"
                  :size="compact ? 'small' : 'default'" disable-transitions>
                  <ElIcon v-if="row.pull?.status === 'running'" class="is-loading"><Loading /></ElIcon>
                  {{ row.pull ? pullStatus[row.pull.status].label : "可用" }}
                  <ElIcon v-if="row.pull?.message || row.pull?.syncWarning"><Warning /></ElIcon>
                </ElTag>
              </ElTooltip>
            </template>
          </Column>
          <template v-if="!compact">
            <Column label="镜像 ID" min-width="162" show-overflow-tooltip>
              <template #default="{ row }">{{ row.imageId || "—" }}</template>
            </Column>
            <Column label="大小" width="115" align="right">
              <template #default="{ row }">{{ formatSize(row.size) }}</template>
            </Column>
            <Column label="创建时间" width="184" align="center">
              <template #default="{ row }">{{ formatTime(row.createTime) }}</template>
            </Column>
          </template>
          <Column label="操作" :resizable="false" :width="compact ? 64 : 152" align="center" fixed="right">
            <template #default="{ row }">
              <ElSpace :direction="compact ? 'vertical' : 'horizontal'">
                <ElButton link type="danger" :disabled="!canDelete(row)"
                  :loading="!!row.id && deleting.get(row.serverId) === row.id" @click="removeImage(row)">删除</ElButton>
                <ElButton v-if="row.imageId?.trim() || !row.pull" link type="primary"
                  :disabled="!row.imageId?.trim() || loading || deleting.has(row.serverId)" @click="showDetails(row)">明细</ElButton>
                <ElButton v-if="row.pull?.status === 'failed'" link type="primary"
                  :disabled="pulls.submitting || deleting.has(row.serverId) || pulls.isPending(row.serverId, row.pull.key)"
                  @click="pulls.submit(row.serverId, [row.pull.key])">重试</ElButton>
              </ElSpace>
            </template>
          </Column>
        </ResizableTable>
        <ElRow class="toolbar" justify="space-between" align="middle">
          <ElText>
            <template v-if="extraCount">{{ total }} 个镜像 · {{ extraCount }} 条拉取记录</template>
            <template v-else>共 {{ total }} 条</template>
            <span v-if="compact && total"> · 第 {{ page }} 页</span>
          </ElText>
          <ManagementPagination :page="page" :page-size="imagePageSize" :total="total"
            :disabled="loading" @change="loadPage" />
        </ElRow>
      </template>
    </SectionCard>
    <DockerImageDetailDrawer v-if="selected" :image="selected" @close="selected = undefined" />
    <DockerImagePullDialog v-if="pullOpen" :servers="servers" :server-id="applied.serverId" :presets="presets"
      @submitted="submitted" @close="pullOpen = false" />
    <DockerImagePullResult v-if="historyOpen" :server-id="applied.serverId"
      @submitted="submitted" @close="historyOpen = false" />
  </div>
</template>

<style scoped>
.workbench--compact .el-card { --el-card-padding: 10px; }
.workbench--compact .el-table :deep(.cell) { padding-inline: 6px; }
</style>
