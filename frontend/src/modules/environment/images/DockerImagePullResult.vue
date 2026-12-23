<script setup lang="ts">
/**
 * 【页面名称】Docker 镜像管理
 * 【页面路径】环境管理->Docker 镜像管理
 * 【页面业务场景描述】按批次回看拉取进度、执行时间、失败原因和同步提示，单独重试失败项。
 */
import ResizableTable from "@/shared/components/ResizableTable.vue";
import ManagementPagination from "@/shared/components/entity/ManagementPagination.vue";
import { computed, ref, watch } from "vue";
import { ElTableColumn } from "element-plus";
import { dockerImages, imagePageSize, type ImagePullItem } from "@/modules/environment/api/dockerImages";
import { useCompactScreen } from "@/shared/composables/useCompactScreen";
import { useDockerImagePullStore } from "./dockerImagePulls";
import { formatTime, pullStatus } from "./dockerImageDisplay";
import { useDockerImagePage } from "./useDockerImagePage";

const props = defineProps<{ serverId?: number }>();
const emit = defineEmits<{ close: []; submitted: [serverId: number] }>();
const visible = ref(true);
const compact = useCompactScreen();
const pulls = useDockerImagePullStore();
const Column = ElTableColumn<ImagePullItem>;
const expanded = ref<number[]>([]);
const { rows, total, page, loading, error, loadPage, refresh } = useDockerImagePage(
  (target, signal) => dockerImages.pullTasks(target, signal, props.serverId),
);
const history = computed(() => rows.value.map(task => {
  if (task.finishedAt) return task;
  return pulls.tasks.find(current => current.taskId === task.taskId) ?? task;
}));

watch(rows, tasks => {
  expanded.value = tasks.length ? [tasks[0].taskId] : [];
  if (tasks.some(task => !task.finishedAt && !pulls.tasks.some(t => t.taskId === task.taskId))) {
    void pulls.refresh();
  }
});

function duration(ms: number | null) {
  if (ms == null) return "—";
  return ms < 1000 ? `${ms} ms` : `${Number((ms / 1000).toFixed(2))} 秒`;
}

async function retry(serverId: number, key: string) {
  if (await pulls.submit(serverId, [key])) {
    visible.value = false;
    emit("submitted", serverId);
  }
}
</script>

<template>
  <ElDrawer v-model="visible" title="拉取记录" size="min(920px, 96vw)" @closed="emit('close')">
    <ElSkeleton v-if="loading" :rows="5" animated />
    <ElAlert v-else-if="error" title="拉取记录加载失败" type="error" show-icon :closable="false">
      <ElButton link type="primary" @click="refresh">重试</ElButton>
    </ElAlert>
    <ElEmpty v-else-if="!history.length" description="暂无拉取记录" />
    <ElCollapse v-else v-model="expanded">
      <ElCollapseItem v-for="task in history" :key="task.taskId" :name="task.taskId">
        <template #title>
          <ElRow class="toolbar" align="middle">
            <strong class="multiline">{{ task.serverName }}</strong>
            <ElTag :type="pullStatus[task.status].type" disable-transitions>{{ pullStatus[task.status].label }}</ElTag>
            <ElText>已完成 {{ task.successCount + task.failCount }} / {{ task.totalCount }}</ElText>
            <ElText type="info">{{ formatTime(task.createdAt) }}</ElText>
          </ElRow>
        </template>
        <ResizableTable v-if="expanded.includes(task.taskId)" :data="task.items" row-key="key" stripe>
          <Column label="镜像" min-width="145">
            <template #default="{ row }">
              <span class="multiline">{{ row.image }}</span>
              <template v-if="compact">
                <div>耗时 {{ duration(row.durationMs) }}</div>
                <ElText size="small" type="info">{{ formatTime(row.finishedAt) }}</ElText>
                <div v-if="row.message || row.syncWarning" class="multiline">{{ row.message || row.syncWarning }}</div>
              </template>
            </template>
          </Column>
          <Column label="状态" width="100" align="center">
            <template #default="{ row }">
              <ElTag :type="pullStatus[row.status].type" disable-transitions>{{ pullStatus[row.status].label }}</ElTag>
              <div v-if="row.status === 'failed'">
                <ElButton link type="primary" :disabled="pulls.submitting || pulls.isPending(task.serverId, row.key)"
                  @click="retry(task.serverId, row.key)">重试</ElButton>
              </div>
            </template>
          </Column>
          <template v-if="!compact">
            <Column label="耗时" width="100">
              <template #default="{ row }">{{ duration(row.durationMs) }}</template>
            </Column>
            <Column label="完成时间" width="184">
              <template #default="{ row }">{{ formatTime(row.finishedAt) }}</template>
            </Column>
            <Column label="结果说明" min-width="150">
              <template #default="{ row }">
                <ElText v-if="row.syncWarning" type="warning">{{ row.syncWarning }}</ElText>
                <span v-else class="multiline">{{ row.message || "—" }}</span>
              </template>
            </Column>
          </template>
        </ResizableTable>
      </ElCollapseItem>
    </ElCollapse>
    <template #footer>
      <ElRow v-if="total" justify="space-between" align="middle">
        <ElText>共 {{ total }} 批 · 第 {{ page }} 页</ElText>
        <ManagementPagination :page="page" :page-size="imagePageSize" :total="total"
          :disabled="loading" @change="loadPage" />
      </ElRow>
    </template>
  </ElDrawer>
</template>

<style scoped>
.el-collapse :deep(.el-collapse-item__header) {
  height: auto;
  padding-block: 12px;
  line-height: 1.5;
}
</style>
