<script setup lang="ts">
/**
 * 【页面名称】开发任务管理
 * 【页面路径】开发工作台->开发任务管理 /development
 * 【页面业务场景描述】查询、新建和编辑开发任务，按任务编号打开独立工作区。
 */
import { useLatestRequest } from "@/shared/composables/useLatestRequest";
import { defineAsyncComponent, onMounted, onScopeDispose, ref } from 'vue';
import { useDevelopmentSelection } from './useDevelopmentSelection';
import { ElMessage } from 'element-plus';
import { Edit, Plus } from '@element-plus/icons-vue';
import ListDetailLayout from '@/shared/components/list-detail/ListDetailLayout.vue';
import SidebarList from '@/shared/components/list-detail/SidebarList.vue';
import SidebarListItem from '@/shared/components/list-detail/SidebarListItem.vue';
import SectionCard from '@/shared/components/SectionCard.vue';
import { developmentApi, type DevelopmentTask, type DevelopmentTaskRow } from '@/modules/development/api/development';
import { errorText, statusText, tag } from '@/modules/development/execution/developmentDisplay';
import DevelopmentWorkspacePage from './DevelopmentWorkspacePage.vue';

const DevelopmentTaskDialog = defineAsyncComponent(() => import('@/modules/development/tasks/DevelopmentTaskDialog.vue'));

const rows = ref<DevelopmentTaskRow[]>([]);
const total = ref(0);
const page = ref(1);
const keyword = ref('');
const appliedKeyword = ref('');
const loading = ref(false);
const listError = ref('');
const drawerOpen = ref(false);
const { selectedId, selectedName, choose } = useDevelopmentSelection(rows, loading);
const listCollapsed = ref(false);
const editor = ref<{ task?: DevelopmentTask }>();
const loadingEditId = ref<string>();
const listRequest = useLatestRequest();
const detailRequest = useLatestRequest();
let disposed = false;

async function loadList(value = appliedKeyword.value) {
  const signal = listRequest.start();
  loading.value = true;
  listError.value = '';
  appliedKeyword.value = value.trim();
  try {
    const result = await developmentApi.list(appliedKeyword.value, page.value, signal);
    if (signal.aborted) return;
    rows.value = result.items; total.value = result.total;
  } catch (error) { if (!signal.aborted) listError.value = errorText(error); }
  finally { if (!signal.aborted) loading.value = false; }
}
async function search(value: string) { page.value = 1; keyword.value = value; await loadList(value); }
async function edit(id: string) {
  if (loadingEditId.value) return;
  const signal = detailRequest.start();
  loadingEditId.value = id;
  try {
    const task = await developmentApi.get(id, signal);
    if (!signal.aborted && task.id === id) editor.value = { task };
  } catch (error) {
    if (!signal.aborted) ElMessage.error(errorText(error));
  } finally {
    if (!signal.aborted) loadingEditId.value = undefined;
  }
}
async function saved(task: DevelopmentTask) {
  const editing = !!editor.value?.task;
  editor.value = undefined;
  if (editing) {
    await loadList();
    return;
  }
  drawerOpen.value = false;
  await choose(task);
  if (!disposed) await search('');
}
onMounted(() => loadList());
onScopeDispose(() => { disposed = true; });
</script>

<template>
  <ListDetailLayout v-model:drawer-open="drawerOpen" v-model:collapsed="listCollapsed" list-title="开发任务">
    <template #list>
      <SidebarList v-model:search="keyword" item-name="开发任务" create-label="新建开发任务"
        :count-text="`共 ${total} 个任务`" :loading="loading" :create-disabled="!!loadingEditId"
        manual-search @create="editor = {}" @submit="search">
        <ElAlert v-if="listError" :title="listError" type="error" :closable="false">
          <ElButton link @click="loadList()">重试</ElButton>
        </ElAlert>
        <SidebarListItem v-for="row in rows" :key="row.id" item-name="开发任务" :label="row.name"
          :disabled="!!loadingEditId"
          :selected="selectedId === row.id" :tooltip="`${row.name} · ${statusText[row.status]}`"
          @select="listCollapsed = true; drawerOpen = false; choose(row)">
          <template #prefix><ElText :type="tag(row.status)">{{ row.status === 'running' ? '●' : '·' }}</ElText></template>
          <template #actions>
            <ElButton text :icon="Edit" title="编辑开发任务" :aria-label="`编辑开发任务：${row.name}`"
              :loading="loadingEditId === row.id" :disabled="!!loadingEditId" @click="edit(row.id)" />
          </template>
        </SidebarListItem>
        <ElEmpty v-if="!loading && !listError && !rows.length" :image-size="48" description="暂无匹配的开发任务" />
        <ElPagination v-if="total > 20" small layout="prev, next" :page-size="20" :total="total" :current-page="page"
          @current-change="page = $event; loadList()" />
      </SidebarList>
    </template>
    <DevelopmentWorkspacePage v-if="selectedId" :key="selectedId" :task-id="selectedId"
      :name="selectedName || '任务会话'" @refresh="loadList()" />
    <SectionCard v-else title="开发任务管理">
      <ElSkeleton v-if="loading" :rows="8" animated />
      <ElEmpty v-else description="创建开发任务，跟踪从需求分析到上线发布的全过程">
        <ElButton type="primary" :icon="Plus" @click="editor = {}">新建开发任务</ElButton>
      </ElEmpty>
    </SectionCard>
  </ListDetailLayout>

  <DevelopmentTaskDialog v-if="editor" :task="editor.task" show-details @close="editor = undefined" @saved="saved" />
</template>
