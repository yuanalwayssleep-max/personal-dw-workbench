<script setup lang="ts">
/**
 * 【页面名称】模型调度日志
 * 【页面路径】agent管理->模型调度日志 /settings/model-logs
 * 【页面业务场景描述】在详情抽屉中按需读取单次调用的输入输出，关闭后释放正文。
 */
import { ref, shallowRef } from "vue";
import { useLatestRequest } from "@/shared/composables/useLatestRequest";
import { requestErrorMessage } from "@/shared/http/client";
import { getLog, type CallDetail } from "./api/modelLog";

const props = defineProps<{ id: string }>();
const emit = defineEmits<{ close: [] }>();
const request = useLatestRequest();
const detail = shallowRef<CallDetail>();
const error = ref("");
const panels = shallowRef<{ title: string; text: string; partial: boolean }[]>([]);
async function load() {
  const signal = request.start();
  error.value = "";
  try {
    const data = await getLog(props.id, signal);
    if (signal.aborted) return;
    detail.value = data;
    panels.value = (["input", "output"] as const).map(side => {
      const value = data[side === "input" ? "input_content" : "output_content"];
      const text = value == null ? "暂无可用正文" : JSON.stringify(value, null, 2);
      return { title: side === "input" ? "模型输入" : "模型输出", text: text.slice(0, 100000),
        partial: text.length > 100000 || data[side === "input" ? "input_truncated" : "output_truncated"] };
    });
  } catch (e) {
    if (!signal.aborted) error.value = requestErrorMessage(e, "读取详情失败");
  }
}
load();
</script>

<template>
  <ElDrawer :model-value="true" title="模型调用详情" size="min(760px, 96vw)" append-to-body @close="emit('close')">
    <ElAlert v-if="error" type="error" :title="error" :closable="false">
      <ElButton link type="primary" @click="load">重试</ElButton>
    </ElAlert>
    <ElSkeleton v-else-if="!detail" animated />
    <div v-else class="stack log-detail">
      <strong>{{ detail.agent_name }} · {{ detail.model_name }}</strong>
      <div>业务入口　{{ detail.entry_name }}</div>
      <div>业务节点　{{ detail.business_node_name }}</div>
      <div>调用阶段　{{ detail.call_stage_name }}</div>
      <div>调用 ID　{{ detail.request_id }}</div>
      <div>执行 ID　{{ detail.run_id }}</div>
      <div v-if="detail.provider_request_id">供应商 ID　{{ detail.provider_request_id }}</div>
      <div v-if="detail.http_status">HTTP 状态　{{ detail.http_status }}</div>
      <ElAlert v-if="detail.error_message" type="error" :title="detail.error_message" :closable="false" />
      <ElAlert v-if="!detail.compression" type="info" :closable="false"
        :title="detail.status === 'running' ? '调用进行中，请稍后刷新' : '当前只有调用统计，正文尚未写入、未采集或已清理。'" />
      <template v-else>
        <section v-for="panel in panels" :key="panel.title">
          <strong>{{ panel.title }}</strong>
          <ElText v-if="panel.partial" type="warning">　正文不完整，最多预览 10 万字符</ElText>
          <pre>{{ panel.text }}</pre>
        </section>
      </template>
    </div>
  </ElDrawer>
</template>

<style scoped>
.log-detail { overflow-wrap: anywhere; }
pre { white-space: pre-wrap; max-height: 42vh; overflow: auto; padding: 14px; border-radius: 6px;
  background: var(--el-fill-color-light); font-size: 13px; line-height: 1.65; }
</style>
