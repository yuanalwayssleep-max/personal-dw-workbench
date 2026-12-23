<script setup lang="ts">
/**
 * 【页面名称】数据库管理
 * 【页面路径】环境管理->数据库管理
 * 【页面业务场景描述】在当前公司内切换环境，协调连接列表、配置编辑、保存选中和删除后的回退。
 */
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { ElMessage, type ScrollbarInstance } from "element-plus";
import { useEnvironmentScope } from "@/app/composables/useEnvironmentScope";
import { connectionError, databaseConnections, type DatabaseConnection } from "@/modules/environment/api/databaseConnections";
import ListDetailLayout from "@/shared/components/list-detail/ListDetailLayout.vue";
import SectionCard from "@/shared/components/SectionCard.vue";
import DatabaseConnectionList from "./DatabaseConnectionList.vue";
import DatabaseConnectionForm from "./DatabaseConnectionForm.vue";

const workspace = useEnvironmentScope();
const environments = computed(() => workspace.companyEnvironments);
const envId = ref<number>();
const rows = ref<DatabaseConnection[]>([]);
const selected = ref<DatabaseConnection>();
const loading = ref(false);
const submitting = ref(false);
const deleting = ref(false);
const loadError = ref("");
const busy = computed(() => loading.value || submitting.value || deleting.value);
const drawer = ref(false);
const formKey = ref(0);
const listKey = ref(0);
const scroll = ref<ScrollbarInstance>();
let request: AbortController | undefined;

function select(row?: DatabaseConnection) {
  drawer.value = false;
  if (row && row === selected.value) return;
  selected.value = row;
  formKey.value++;
  scroll.value?.setScrollTop(0);
}

async function load(id: number) {
  request?.abort();
  const { signal } = request = new AbortController();
  loading.value = true;
  loadError.value = "";
  try {
    const items = await databaseConnections.list(id, signal);
    if (signal.aborted) return;
    // 新环境加载成功后再切换，失败时保留原环境和正在编辑的表单。
    envId.value = id;
    rows.value = items;
    listKey.value++;
    select(items[0]);
  } catch (error) {
    if (signal.aborted) return;
    const { message } = connectionError(error, "连接列表加载失败，请重试");
    if (!envId.value) loadError.value = message;
    ElMessage.error(message);
  } finally {
    if (!signal.aborted) loading.value = false;
  }
}

watch(environments, options => {
  if (options.some(item => item.id === envId.value)) return;
  request?.abort();
  envId.value = undefined;
  selected.value = undefined;
  rows.value = [];
  loading.value = submitting.value = deleting.value = false;
  loadError.value = "";
  const id = workspace.defaultEnvironmentId ?? options[0]?.id;
  if (id != null) void load(id);
}, { immediate: true });

function saved(row: DatabaseConnection) {
  rows.value = [row, ...rows.value.filter(item => item.id !== row.id)];
  listKey.value++;
  select(row);
}

async function remove(row: DatabaseConnection) {
  const id = envId.value;
  if (busy.value || id == null || !rows.value.includes(row)) return;
  deleting.value = true;
  try {
    await databaseConnections.remove(id, row.id);
    if (id !== envId.value) return;
    rows.value = rows.value.filter(item => item.id !== row.id);
    if (selected.value?.id === row.id) select(rows.value[0]);
    ElMessage.success("删除成功");
  } catch (error) {
    if (id === envId.value) ElMessage.error(connectionError(error, "删除失败，请重试").message);
  } finally {
    if (id === envId.value) deleting.value = false;
  }
}

onBeforeUnmount(() => {
  request?.abort();
  envId.value = undefined;
});
</script>

<template>
  <ListDetailLayout v-model:drawer-open="drawer" list-title="连接列表">
    <template #list>
      <DatabaseConnectionList :key="listKey" :rows="rows" :selected-id="selected?.id"
        :loading="loading || workspace.loading" :disabled="busy || envId == null" @select="select" @remove="remove" />
    </template>
    <ElScrollbar ref="scroll" class="configuration" aria-label="连接配置">
      <SectionCard class="list-detail-panel" title="数据库连接配置" shadow="never">
        <template #actions>
          <ElRow align="middle" class="toolbar">
            <ElText type="info">当前环境</ElText>
            <ElSelect class="environment" aria-label="当前环境" :model-value="envId"
              :disabled="busy || !environments.length" filterable placeholder="请选择环境" @change="load">
              <ElOption v-for="env in environments" :key="env.id" :label="env.environment_name" :value="env.id" />
            </ElSelect>
          </ElRow>
        </template>
        <ElAlert v-if="loadError" :title="loadError" type="error" show-icon :closable="false">
          <ElButton link type="primary" @click="load(workspace.defaultEnvironmentId ?? environments[0].id)">重试</ElButton>
        </ElAlert>
        <template v-if="envId != null">
          <ElRow align="middle" class="toolbar">
            <ElTag disable-transitions>{{ selected ? "编辑连接" : "新增连接" }}</ElTag>
            <ElText v-if="selected" truncated>{{ selected.connName }}</ElText>
          </ElRow>
          <DatabaseConnectionForm :key="formKey" v-model:busy="submitting" :env-id="envId"
            :row="selected" :rows="rows" :disabled="loading || deleting" @saved="saved" />
        </template>
        <ElSkeleton v-else-if="workspace.loading || loading" :rows="6" animated />
        <ElEmpty v-else-if="!loadError" :description="workspace.error ? '环境加载失败' : '当前公司暂无环境'">
          <ElButton v-if="workspace.error" @click="workspace.loadScope()">重试</ElButton>
        </ElEmpty>
      </SectionCard>
    </ElScrollbar>
  </ListDetailLayout>
</template>

<style scoped>
.configuration { min-width: 0; min-height: 0; }
.environment { width: 196px; }
.workbench--compact .environment { width: 155px; }
</style>
