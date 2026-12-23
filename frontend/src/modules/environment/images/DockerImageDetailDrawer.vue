<script setup lang="ts">
/**
 * 【页面名称】Docker 镜像管理
 * 【页面路径】环境管理->Docker 镜像管理
 * 【页面业务场景描述】从当前行查看镜像基本信息，按层序号分页查询、刷新当前镜像的层明细。
 */
import ResizableTable from "@/shared/components/ResizableTable.vue";
import ManagementPagination from "@/shared/components/entity/ManagementPagination.vue";
import { ref } from "vue";
import { ElTableColumn } from "element-plus";
import { Refresh } from "@element-plus/icons-vue";
import { dockerImages, imagePageSize, missingImage, type DockerImage, type ImageLayer } from "@/modules/environment/api/dockerImages";
import { useCompactScreen } from "@/shared/composables/useCompactScreen";
import { formatSize, formatTime } from "./dockerImageDisplay";
import { useDockerImagePage } from "./useDockerImagePage";

const props = defineProps<{ image: DockerImage & { imageId: string } }>();
const emit = defineEmits<{ close: [] }>();
const visible = ref(true);
const compact = useCompactScreen();
const Column = ElTableColumn<ImageLayer>;
const { rows, total, page, loading, error, loadPage, refresh, cancel } = useDockerImagePage(
  (target, signal) => dockerImages.layers(props.image.imageId, target, signal),
);
</script>

<template>
  <ElDrawer v-model="visible" title="镜像明细" size="min(960px, 96vw)" @close="cancel" @closed="emit('close')">
    <div class="stack">
      <ElDescriptions title="基本信息" class="image-info" :column="compact ? 1 : 2" border label-width="96px">
        <ElDescriptionsItem v-if="image.imageName" label="镜像名称">{{ image.imageName }}</ElDescriptionsItem>
        <ElDescriptionsItem v-if="image.tag" label="Tag">{{ image.tag }}</ElDescriptionsItem>
        <ElDescriptionsItem v-if="image.serverName" label="服务器">{{ image.serverName }}</ElDescriptionsItem>
        <ElDescriptionsItem v-if="image.repository" label="来源仓库">{{ image.repository }}</ElDescriptionsItem>
        <ElDescriptionsItem v-if="image.size != null" label="大小">{{ formatSize(image.size) }}</ElDescriptionsItem>
        <ElDescriptionsItem v-if="image.createTime" label="创建时间">{{ formatTime(image.createTime) }}</ElDescriptionsItem>
        <ElDescriptionsItem label="镜像 ID" :span="compact ? 1 : 2">{{ image.imageId }}</ElDescriptionsItem>
      </ElDescriptions>
      <ElRow justify="space-between" align="middle">
        <strong>层明细</strong>
        <ElButton v-if="error !== missingImage" :icon="Refresh" :disabled="loading" @click="refresh">刷新</ElButton>
      </ElRow>
      <ElAlert v-if="error === missingImage" type="warning" :title="error" show-icon :closable="false" />
      <ElAlert v-else-if="error" type="error" :title="error" show-icon :closable="false">
        <ElButton link type="primary" @click="refresh">重试</ElButton>
      </ElAlert>
      <ResizableTable v-else v-loading="loading" element-loading-text="加载中" :data="rows" stripe row-key="layerOrder"
        :max-height="compact ? undefined : 'max(220px, calc(100dvh - 460px))'" :empty-text="loading ? ' ' : '暂无明细数据'">
        <Column label="层序号" prop="layerOrder" :width="compact ? 74 : 90" align="center" />
        <Column v-if="compact" label="层摘要 (Digest) / 层大小 / 创建时间">
          <template #default="{ row }">
            <div class="multiline">{{ row.layerDigest }}</div>
            <div>{{ formatSize(row.layerSize) }}</div>
            <ElText size="small" type="info">{{ formatTime(row.createTime) }}</ElText>
          </template>
        </Column>
        <template v-else>
          <Column label="层摘要 (Digest)" prop="layerDigest" min-width="200" show-overflow-tooltip />
          <Column label="层大小" width="120" align="right">
            <template #default="{ row }">{{ formatSize(row.layerSize) }}</template>
          </Column>
          <Column label="创建时间" width="190" align="center">
            <template #default="{ row }">{{ formatTime(row.createTime) }}</template>
          </Column>
        </template>
      </ResizableTable>
    </div>
    <template #footer>
      <ElRow v-if="!error && (!loading || total)" class="toolbar" justify="space-between" align="middle">
        <ElText>共 {{ total }} 条 · 第 {{ page }} 页</ElText>
        <ManagementPagination :page="page" :page-size="imagePageSize" :total="total"
          always-show :disabled="loading" @change="loadPage" />
      </ElRow>
    </template>
  </ElDrawer>
</template>

<style scoped>
.image-info :deep(.el-descriptions__content) { overflow-wrap: anywhere; }
</style>
