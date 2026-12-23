<script setup lang="ts">
/**
 * 【页面名称】开发任务管理
 * 【页面路径】开发工作台->开发任务管理 /development
 * 【页面业务场景描述】新建任务时通过项目模块搜索仓库，编辑时回显已有任务信息并选择开发服务器。
 */
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue';
import { ElMessage, type ScrollbarInstance } from 'element-plus';
import { listCodeRepoOptions, type CodeRepoOption } from '@/modules/projects';
import { developmentApi, isDevelopmentServerMissing, type DevelopmentTask } from '@/modules/development/api/development';
import { servers, type ServerOption } from '@/modules/environment';
import { useProjectScope } from "@/app/composables/useProjectScope";
import { useWorkspaceOptions } from '@/app/composables/useWorkspaceOptions';
import { useLatestRequest } from '@/shared/composables/useLatestRequest';
import { errorText } from '@/modules/development/execution/developmentDisplay';

const props = defineProps<{ task?: DevelopmentTask; showDetails?: boolean }>();
const emit = defineEmits<{ close: []; saved: [task: DevelopmentTask] }>();
const workspace = props.task ? undefined : useProjectScope();
const workspaceOptions = props.task ? undefined : useWorkspaceOptions();
const title = computed(() => !props.task ? '新建开发任务' : props.showDetails ? '编辑开发任务' : '修改开发服务器');
const serverOnly = computed(() => !!props.task && !props.showDetails);
const running = computed(() => props.task?.status === 'running');
const visible = ref(true);
const scroll = ref<ScrollbarInstance>();
const form = reactive({
  name: props.task?.name ?? '',
  requirement: props.task?.requirement ?? '',
  repo_id: props.task?.repo_id,
  project_id: props.task?.project_id ?? workspace?.activeProjectId ?? undefined,
  dev_server_id: props.task?.dev_server_id ?? undefined,
});
// 直达工作台时项目选项可能尚未到达，只补一次默认值，保留手动选择和清空。
const projectEdited = ref(false);
if (workspace && !form.project_id) {
  watch(() => workspace.activeProjectId, id => {
    if (id && !projectEdited.value) form.project_id = id;
  }, { once: true });
}
// 编辑时使用任务保存的项目和仓库信息，避免被当前项目或仓库默认分支覆盖。
const projects = computed(() => {
  if (!props.task) return workspaceOptions?.managedProjects ?? [];
  const { project_id, project_name } = props.task;
  return project_id ? [{ id: project_id, name: project_name || project_id }] : [];
});
const repos = ref<CodeRepoOption[]>(props.task
  ? [{ id: props.task.repo_id, repoUrl: props.task.repo_url, defaultBranch: props.task.branch }]
  : []);
const repoError = ref('');
const repoLoading = ref(false);
const saving = ref(false);
const formError = ref('');
const serverError = ref('');
const serverLoading = ref(true);
const serverLoadFailed = ref(false);
const serverList = ref<ServerOption[]>([]);
const keyword = ref('');
const emptyText = '暂无可用服务器，请先在服务器管理中添加或启用服务器';
const missingText = '所选开发服务器不可用，请重新选择';
watch([serverError, formError, serverLoadFailed], () => {
  const wrap = scroll.value?.wrapRef;
  if (wrap && (serverError.value || formError.value || serverLoadFailed.value)) scroll.value?.setScrollTop(wrap.scrollHeight);
}, { flush: 'post' });
const options = computed(() => {
  const key = keyword.value.trim().toLowerCase();
  return key ? serverList.value.filter(item =>
    item.name.toLowerCase().includes(key) || item.host.toLowerCase().includes(key)) : serverList.value;
});
let disposed = false;
const repoRequest = useLatestRequest();
const serverRequest = useLatestRequest();

async function loadRepos(value = '') {
  const signal = repoRequest.start();
  repoLoading.value = true;
  repoError.value = '';
  try {
    const options = await listCodeRepoOptions(value, signal);
    if (!signal.aborted) repos.value = options;
  } catch (error) {
    if (!signal.aborted) repoError.value = errorText(error);
  } finally {
    if (!signal.aborted) repoLoading.value = false;
  }
}

async function loadServers() {
  const signal = serverRequest.start();
  serverLoading.value = true;
  serverLoadFailed.value = false;
  keyword.value = '';
  serverList.value = [];
  try {
    const items = await servers.options(signal);
    if (signal.aborted) return;
    serverList.value = items;
    if (form.dev_server_id != null && !items.some(item => item.id === form.dev_server_id)) {
      form.dev_server_id = undefined;
      serverError.value = missingText;
    }
  } catch {
    if (!signal.aborted) serverLoadFailed.value = true;
  } finally {
    if (!signal.aborted) serverLoading.value = false;
  }
}

async function submit() {
  if (running.value || saving.value || serverLoading.value || serverLoadFailed.value || workspace?.loading) return;
  const id = form.dev_server_id;
  formError.value = '';
  if (id == null) {
    serverError.value = '请选择开发服务器';
    return;
  }
  if (!Number.isSafeInteger(id) || !serverList.value.some(item => item.id === id)) {
    resetServer();
    return;
  }
  saving.value = true;
  try {
    let saved: DevelopmentTask;
    if (props.task) {
      saved = await developmentApi.updateServer(props.task.id, { dev_server_id: id, expected_revision: props.task.revision });
    } else {
      if (!form.name.trim() || !form.repo_id || !form.requirement.trim()) {
        formError.value = '请填写任务名称、代码仓库和原始需求';
        return;
      }
      saved = await developmentApi.create({
        ...form, name: form.name.trim(), repo_id: form.repo_id, requirement: form.requirement.trim(), dev_server_id: id,
      });
    }
    if (disposed) return;
    ElMessage.success('保存成功');
    emit('saved', saved);
  } catch (error) {
    if (disposed) return;
    if (isDevelopmentServerMissing(error)) resetServer();
    else formError.value = errorText(error);
  } finally {
    saving.value = false;
  }
}

function resetServer() {
  form.dev_server_id = undefined;
  serverError.value = missingText;
  void loadServers();
}

onMounted(() => {
  if (!props.task) void loadRepos();
  void loadServers();
});
onBeforeUnmount(() => { disposed = true; });
</script>

<template>
  <ElDialog v-model="visible" :title="title" append-to-body
    :width="serverOnly ? 'min(480px, 94vw)' : 'min(720px, 94vw)'" top="5vh" :close-on-click-modal="false"
    :close-on-press-escape="!saving" :show-close="!saving" @closed="emit('close')">
    <ElScrollbar ref="scroll" max-height="calc(90dvh - 140px)">
      <ElForm label-position="top" :disabled="saving || running" @submit.prevent="submit">
        <ElFormItem v-if="serverOnly" label="任务名称"><ElText class="multiline">{{ form.name }}</ElText></ElFormItem>
        <template v-else>
          <ElFormItem label="任务名称" required>
            <ElInput v-model="form.name" :readonly="!!task" maxlength="128" placeholder="例如：优化项目查询页面" />
          </ElFormItem>
          <ElFormItem label="所属项目">
            <ElSelect v-model="form.project_id" clearable :disabled="!!task" :loading="workspace?.loading"
              :placeholder="task ? '未关联项目' : '可选，关联当前项目'" @change="projectEdited = true">
              <ElOption v-for="project in projects" :key="project.id" :label="project.name" :value="project.id" />
            </ElSelect>
          </ElFormItem>
          <ElAlert v-if="workspace?.error" title="项目选项加载失败" type="error" :closable="false">
            <ElButton link type="primary" @click="workspace.loadScope()">重试</ElButton>
          </ElAlert>
          <ElFormItem label="代码仓库" required>
            <ElSelect v-model="form.repo_id" filterable remote :remote-method="loadRepos" :disabled="!!task"
              :loading="repoLoading" placeholder="搜索已登记仓库，使用其默认分支">
              <ElOption v-for="repo in repos" :key="repo.id" :value="repo.id" :label="`${repo.repoUrl} · ${repo.defaultBranch}`" />
            </ElSelect>
          </ElFormItem>
          <ElAlert v-if="repoError" :title="repoError" type="error" :closable="false"><ElButton link @click="loadRepos()">重试</ElButton></ElAlert>
        </template>
        <ElFormItem label="开发服务器" required :error="serverError">
          <ElSelect v-model="form.dev_server_id" filterable clearable placeholder="请选择开发服务器"
            :filter-method="(value: string) => keyword = value" :loading="serverLoading" :disabled="serverLoadFailed || serverLoading"
            :no-data-text="emptyText" no-match-text="未找到匹配的开发服务器" @change="serverError = ''"
            @visible-change="open => { if (!open) keyword = '' }">
            <ElOption v-for="item in options" :key="item.id" :value="item.id" :label="item.name + ' · ' + item.host" />
          </ElSelect>
          <ElText v-if="running" type="warning" size="small">任务执行中，暂时无法修改开发服务器</ElText>
        </ElFormItem>
        <ElAlert v-if="serverLoadFailed" type="error" title="开发服务器列表加载失败" :closable="false">
          <ElButton link type="primary" @click="loadServers">重新加载</ElButton>
        </ElAlert>
        <ElText v-else-if="!serverLoading && !serverList.length" type="info">{{ emptyText }}</ElText>
        <ElFormItem v-if="!serverOnly" label="原始需求" required>
          <ElInput v-model="form.requirement" type="textarea" :readonly="!!task" :rows="7" maxlength="100000"
            placeholder="描述目标、范围和验收标准，需求分析 Agent 将从产品设计开始处理" />
        </ElFormItem>
        <ElAlert v-if="formError" :title="formError" type="error" :closable="false" />
      </ElForm>
    </ElScrollbar>
    <template #footer>
      <ElButton :disabled="saving" @click="visible = false">取消</ElButton>
      <ElButton type="primary" :loading="saving" :disabled="running || serverLoading || serverLoadFailed || workspace?.loading" @click="submit">
        {{ task ? '保存' : '创建任务' }}
      </ElButton>
    </template>
  </ElDialog>
</template>

<style scoped>
.el-form { padding: 1px 4px; }
:deep(.el-form-item__error) { position: static; line-height: 1.5; }
</style>
