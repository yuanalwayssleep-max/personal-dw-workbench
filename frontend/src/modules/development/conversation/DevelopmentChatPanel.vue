<script setup lang="ts">
/**
 * 【页面名称】开发任务管理
 * 【页面路径】开发工作台->开发任务管理 /development
 * 【页面业务场景描述】分批查看任务会话，发送补充意见，重试失败消息并展示单节点重跑记录。
 */
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue';
import { ElMessage, type ScrollbarInstance } from 'element-plus';
import { ChatDotRound, Promotion, RefreshRight } from '@element-plus/icons-vue';
import SectionCard from '@/shared/components/SectionCard.vue';
import { workspaceApi, type WorkspaceMessage } from '@/modules/development/api/developmentWorkspace';
import { date } from '@/modules/development/execution/developmentDisplay';

const props = defineProps<{
  taskId: string;
  name: string;
  hasCandidates: boolean;
  reexecuting: boolean;
  submitting: boolean;
}>();
defineEmits<{ rerun: [] }>();
type Message = WorkspaceMessage & { state?: 'sending' | 'failed' };
const roles = { user: '我', assistant: '助手', system: '系统' };
const history = ref<ScrollbarInstance>();
const messages = ref<Message[]>([]);
const loading = ref(true);
const error = ref(false);
const more = ref(false);
const loadingMore = ref(false);
const draft = ref('');
const controller = new AbortController();
const { signal } = controller;
let page = 0;
let localId = 0;
const posting = computed(() => messages.value.some(message => message.state === 'sending'));
const ordered = computed(() => [...messages.value].sort((a, b) =>
  Number(!!a.state) - Number(!!b.state) || Date.parse(a.createTime) - Date.parse(b.createTime) || Number(a.id) - Number(b.id)));
const noCandidates = computed(() => !props.hasCandidates && !props.reexecuting);

async function bottom() {
  await nextTick();
  const wrap = history.value?.wrapRef;
  if (wrap) history.value?.setScrollTop(wrap.scrollHeight);
}
function append(message: WorkspaceMessage) {
  if (!messages.value.some(item => item.id === message.id)) messages.value.push(message);
  void bottom();
}

async function load(earlier = false) {
  if (earlier) loadingMore.value = true;
  else loading.value = true;
  error.value = false;
  try {
    const result = await workspaceApi.messages(props.taskId, page + 1, signal);
    if (signal.aborted) return;
    const wrap = history.value?.wrapRef;
    const height = wrap?.scrollHeight ?? 0;
    const top = wrap?.scrollTop ?? 0;
    const ids = new Set(messages.value.map(item => item.id));
    messages.value.unshift(...result.list.filter(item => !ids.has(item.id)));
    page++;
    more.value = !!result.list.length && messages.value.filter(item => !item.state).length < result.total;
    loading.value = false;
    if (earlier && wrap) {
      await nextTick();
      history.value?.setScrollTop(top + wrap.scrollHeight - height);
    } else void bottom();
  } catch {
    if (signal.aborted) return;
    if (earlier) ElMessage.error('历史消息加载失败，请重试');
    else error.value = true;
  } finally {
    loading.value = false;
    loadingMore.value = false;
  }
}

async function send(retry?: Message) {
  if (posting.value || loading.value || props.submitting) return;
  const content = retry?.content ?? draft.value.trim();
  if (!content) return void ElMessage.warning('请输入内容');
  if (Array.from(content).length > 20000 || content.includes('\0')) {
    return void ElMessage.warning('消息最多 20000 字且不能包含空字符');
  }
  const id = retry?.id ?? `local-${++localId}`;
  if (retry) retry.state = 'sending';
  else {
    messages.value.push({ id, content, role: 'user', createTime: new Date().toISOString(), state: 'sending' });
    draft.value = '';
    void bottom();
  }
  try {
    const saved = await workspaceApi.send(props.taskId, content);
    if (signal.aborted) return;
    messages.value = messages.value.filter(item => item.id !== id);
    append(saved);
  } catch {
    const message = messages.value.find(item => item.id === id);
    if (message) message.state = 'failed';
  }
}
function enter(event: Event) {
  if (!(event instanceof KeyboardEvent) || event.isComposing || event.keyCode === 229 || event.shiftKey) return;
  event.preventDefault();
  if (!event.repeat) void send();
}
onMounted(() => void load());
onBeforeUnmount(() => controller.abort());
defineExpose({ append });
</script>

<template>
  <SectionCard :title="name" class="chat-panel" shadow="never">
    <ElScrollbar ref="history" class="history">
      <ElSkeleton v-if="loading" :rows="6" animated />
      <ElAlert v-if="error" title="会话加载失败" type="error" :closable="false">
        <ElButton link type="primary" @click="load()">重新加载</ElButton>
      </ElAlert>
      <div v-if="!loading && messages.length" class="thread" role="log" aria-label="任务会话" aria-live="polite">
        <ElButton v-if="more" link type="primary" :loading="loadingMore" @click="load(true)">加载更早消息</ElButton>
        <article v-for="item in ordered" :key="item.id" :class="item.role">
          <div class="metadata">
            <strong>{{ roles[item.role] }}</strong>
            <time :datetime="item.createTime">{{ date(item.createTime) }}</time>
          </div>
          <div class="bubble multiline">{{ item.content }}</div>
          <ElText v-if="item.state === 'sending'" type="info" size="small">发送中</ElText>
          <ElSpace v-else-if="item.state === 'failed'">
            <ElText type="danger" size="small">发送失败</ElText>
            <ElButton link type="primary" :icon="RefreshRight" :disabled="posting" @click="send(item)">重试</ElButton>
          </ElSpace>
        </article>
      </div>
      <div v-else-if="!error && !loading" class="empty">
        <ElIcon :size="38"><ChatDotRound /></ElIcon>
        <strong>暂无会话消息</strong>
        <ElText type="info">在这里补充需求或说明修改意见</ElText>
      </div>
    </ElScrollbar>
    <div class="composer">
      <ElInput v-model="draft" type="textarea" :autosize="{ minRows: 2, maxRows: 5 }" resize="none"
        aria-label="任务消息" placeholder="输入消息，Shift + Enter 换行" @keydown.enter="enter" />
      <ElRow justify="space-between" align="middle">
        <ElTooltip :disabled="!noCandidates" content="暂无可重新执行的节点" placement="top">
          <span :tabindex="noCandidates ? 0 : undefined">
            <ElButton :icon="RefreshRight" :disabled="noCandidates || posting || submitting" @click="$emit('rerun')">
              重新执行节点
            </ElButton>
          </span>
        </ElTooltip>
        <ElButton type="primary" :icon="Promotion" :disabled="loading || submitting" :loading="posting" @click="send()">发送</ElButton>
      </ElRow>
    </div>
  </SectionCard>
</template>

<style scoped>
.chat-panel :deep(.el-card__header strong) { flex: 1; min-width: 0; overflow-wrap: anywhere; }
.chat-panel :deep(.el-card__body) { grid-template-rows: minmax(0, 1fr) auto; }
.history :deep(.el-scrollbar__view) { min-height: 100%; display: grid; align-content: start; }
.history :deep(.el-scrollbar__view:has(.empty)) { align-content: center; }
.empty, .thread, article { display: grid; grid-template-columns: minmax(0, 1fr); }
.empty { justify-items: center; text-align: center; gap: 10px; color: var(--el-color-primary); }
.thread { gap: 20px; padding: 4px 6px; }
article { gap: 6px; justify-items: start; }
.user { justify-items: end; }
.metadata { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; font-size: var(--el-font-size-small); }
time { color: var(--el-text-color-secondary); }
.bubble { max-width: 88%; padding: 10px 14px; border: var(--el-border); border-radius: 2px 12px 12px; line-height: 1.7; background: var(--el-bg-color); }
.user .bubble { background: var(--el-color-primary-light-9); border-color: var(--el-color-primary-light-7); border-radius: 12px 2px 12px 12px; }
.system { justify-items: center; color: var(--el-text-color-secondary); font-size: var(--el-font-size-small); }
.system .bubble { padding: 4px 10px; background: var(--el-fill-color-light); border: 0; border-radius: var(--el-border-radius-base); }
.composer { border: var(--el-border); padding: 12px; border-radius: var(--el-card-border-radius); background: var(--el-bg-color); }
.composer:focus-within { border-color: var(--el-color-primary-light-5); }
.composer :deep(.el-textarea__inner) { padding: 0; box-shadow: none; }
.composer .el-row { gap: 6px; margin-top: 10px; }
.workbench--compact .composer { padding: 8px; }
</style>
