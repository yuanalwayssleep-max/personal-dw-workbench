<script setup lang="ts">
/**
 * 【页面名称】智能问答
 * 【页面路径】智能问答
 * 【页面业务场景描述】管理草稿附件的展示、重试和删除，按需预览图片或下载回复文件。
 */
import { computed, onMounted, onScopeDispose, ref, watch } from "vue";
import { Close, Document, Download, Picture } from "@element-plus/icons-vue";
import { ElMessage } from "element-plus";
import { useLatestRequest } from "@/shared/composables/useLatestRequest";
import { isRequestCanceled, requestErrorMessage } from "@/shared/http/client";
import { downloadBlob } from "@/shared/utils/downloadBlob";
import { attachmentDownloadPath, dataQa } from "./api/dataQa";
import type { QaAttachment, QaUpload } from "./types";

const props = defineProps<{ item: QaAttachment | QaUpload; disabled?: boolean; reply?: boolean }>();
const emit = defineEmits<{ retry: [id: number]; remove: [id: number] }>();
const draft = computed(() => "file" in props.item ? props.item : undefined);
const name = computed(() => "file" in props.item ? props.item.file.name : props.item.fileName);
const size = computed(() => {
  const bytes = "file" in props.item ? props.item.file.size : props.item.fileSize;
  if (bytes < 1024) return bytes + " B";
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + " KB";
  return (bytes / 1024 / 1024).toFixed(1) + " MB";
});

const card = ref<HTMLElement>();
const visible = ref(false);
const thumbnail = ref("");
const previewFailed = ref(false);
const request = useLatestRequest();
const downloadPath = computed(() => props.reply && "attachmentId" in props.item && props.item.fileType === "file"
  ? attachmentDownloadPath(props.item) : undefined);
const downloading = ref(false);
async function download() {
  if (!downloadPath.value || downloading.value) return;
  const signal = request.start();
  downloading.value = true;
  try {
    const blob = await dataQa.download(downloadPath.value, signal);
    if (!signal.aborted) downloadBlob(blob, name.value);
  } catch (error) {
    if (!signal.aborted && !isRequestCanceled(error)) ElMessage.error(requestErrorMessage(error, "附件下载失败"));
  } finally {
    if (!signal.aborted) downloading.value = false;
  }
}

let observer: IntersectionObserver | undefined;
// 历史记录可以连续翻页，图片接近可见区域才发起鉴权请求。
onMounted(() => {
  if (props.item.fileType !== "image" || !card.value) return;
  if (draft.value || typeof IntersectionObserver === "undefined") {
    visible.value = true;
    return;
  }
  observer = new IntersectionObserver(entries => {
    if (entries.some(entry => entry.isIntersecting)) {
      visible.value = true;
      observer?.disconnect();
    }
  });
  observer.observe(card.value);
});
onScopeDispose(() => observer?.disconnect());

watch(visible, async (show, _, onCleanup) => {
  if (!show) return;
  const signal = request.start();
  onCleanup(() => {
    request.cancel();
    if (thumbnail.value) URL.revokeObjectURL(thumbnail.value);
  });
  try {
    const image = "file" in props.item ? props.item.file : await dataQa.preview(props.item.attachmentId, signal);
    if (!signal.aborted) thumbnail.value = URL.createObjectURL(image);
  } catch {
    if (!signal.aborted) previewFailed.value = true;
  }
});
</script>

<template>
  <div ref="card" class="attachment" :class="{ failed: draft?.status === 'failed' }">
    <ElImage v-if="thumbnail && !previewFailed" class="thumb" :src="thumbnail" :alt="name" fit="cover"
      :preview-src-list="[thumbnail]" preview-teleported @error="previewFailed = true" />
    <ElIcon v-else class="file-icon" :size="20"><Picture v-if="item.fileType === 'image'" /><Document v-else /></ElIcon>
    <div class="description">
      <ElText truncated :title="name">{{ name }}</ElText>
      <template v-if="draft?.status === 'uploading'">
        <ElText type="info" size="small">{{ draft.progress === 100 ? '正在处理…' : '上传中 ' + draft.progress + '%' }}</ElText>
        <ElProgress :percentage="draft.progress" :indeterminate="draft.progress === 100" :stroke-width="3" :show-text="false" />
      </template>
      <ElTooltip v-else-if="draft?.status === 'failed'" :content="draft.error" placement="top">
        <ElButton link type="danger" size="small" :disabled="disabled" @click="emit('retry', draft.localId)">
          上传失败，点击重试
        </ElButton>
      </ElTooltip>
      <ElText v-else size="small" type="info">{{ previewFailed ? '图片预览失败' : size }}</ElText>
    </div>
    <ElButton v-if="draft" text circle size="small" :icon="Close" :aria-label="'删除附件 ' + name"
      :disabled="disabled" @click="emit('remove', draft.localId)" />
    <ElButton v-else-if="downloadPath" text circle size="small" :icon="Download" :aria-label="'下载附件 ' + name"
      :loading="downloading" @click="download" />
  </div>
</template>

<style scoped>
.attachment {
  display: grid;
  grid-template-columns: 36px minmax(0, 1fr) auto;
  align-items: center;
  gap: 8px;
  box-sizing: border-box;
  width: min(242px, 100%);
  min-width: 0;
  padding: 8px;
  border: 1px solid var(--el-border-color-light);
  border-radius: var(--el-border-radius-base);
  background: var(--el-bg-color-page);
}
.failed { border-color: var(--el-color-danger-light-5); }
.thumb, .file-icon { width: 36px; height: 36px; border-radius: var(--el-border-radius-base); }
.file-icon { background: var(--el-color-primary-light-9); color: var(--el-color-primary); }
.description { display: grid; grid-template-columns: minmax(0, 1fr); gap: 3px; }
.description .el-button { justify-self: start; max-width: 100%; white-space: normal; }
</style>
