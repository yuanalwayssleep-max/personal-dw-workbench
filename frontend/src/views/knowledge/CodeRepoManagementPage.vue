<script setup lang="ts">
/**
 * 【页面名称】代码仓库知识库
 * 【页面路径】知识库->代码仓库知识库
 * 【页面业务场景描述】管理已登记的仓库，手动同步代码并查看最近同步时间和失败原因。
 */
import { ref } from "vue";
import { ElTableColumn } from "element-plus";
import type { CodeRepo } from "@/api/codeRepo";
import SectionCard from "@/components/SectionCard.vue";
import { useCompactScreen } from "@/composables/useCompactScreen";
import CodeRepoDialog from "./CodeRepoDialog.vue";
import { useCodeRepos } from "./useCodeRepos";

const RepoColumn = ElTableColumn<CodeRepo>;
const compact = useCompactScreen();
const editor = ref<{ repo?: CodeRepo }>();
const {
  keyword, appliedKeyword, page, pageSize, total, rows, loading, errorMessage, pending,
  loadPage, search, reset, locked, sync, remove,
} = useCodeRepos();

const statuses = {
  WAITING: { label: "待同步", type: "info" },
  SYNCING: { label: "同步中", type: "warning" },
  SUCCESS: { label: "成功", type: "success" },
  FAILED: { label: "失败", type: "danger" },
} as const;
const time = new Intl.DateTimeFormat("zh-CN", { dateStyle: "medium", timeStyle: "medium", hour12: false });

function syncTime(value: string | null) {
  if (!value) return "—";
  // 仓库接口的无时区时间戳按 UTC 存储。
  const timestamp = /(?:Z|[+-]\d{2}:\d{2})$/i.test(value) ? value : value + "Z";
  return time.format(new Date(timestamp));
}
</script>

<template>
  <div class="stack">
    <ElCard>
      <ElForm class="filters" :label-position="compact ? 'top' : 'right'" :disabled="!!pending" @submit.prevent="search">
        <ElFormItem label="仓库地址">
          <ElInput v-model="keyword" clearable placeholder="请输入仓库地址关键词" maxlength="512"
            @input="value => !value && appliedKeyword && reset()" />
        </ElFormItem>
        <ElSpace>
          <ElButton type="primary" native-type="submit" :loading="loading">查询</ElButton>
          <ElButton @click="reset">重置</ElButton>
        </ElSpace>
      </ElForm>
    </ElCard>

    <SectionCard title="代码仓库知识库">
      <template #actions>
        <ElButton type="primary" :disabled="!!pending" @click="editor = {}">新增仓库</ElButton>
      </template>
      <ElAlert v-if="errorMessage" type="error" :title="errorMessage" :closable="false" show-icon>
        <ElButton link type="primary" :disabled="!!pending" @click="loadPage(page)">重试</ElButton>
      </ElAlert>
      <ElTable v-if="!errorMessage || rows.length" v-loading="loading" :data="rows" row-key="id" stripe
        :empty-text="appliedKeyword ? '未找到匹配的仓库' : '暂无仓库，请点击「新增仓库」进行登记'">
        <RepoColumn v-if="compact" label="仓库信息">
          <template #default="{ row }">
            <strong>{{ row.repoUrl }}</strong>
            <div>{{ row.projectDesc }}</div>
            <div>默认分支 {{ row.defaultBranch }}</div>
            <ElTag :type="statuses[row.syncStatus].type">{{ statuses[row.syncStatus].label }}</ElTag>
            <div v-if="row.failReason"><ElText type="danger">{{ row.failReason }}</ElText></div>
            <div><ElText size="small" type="info">最近同步时间 {{ syncTime(row.lastSyncTime) }}</ElText></div>
          </template>
        </RepoColumn>
        <template v-else>
          <RepoColumn prop="repoUrl" label="仓库地址" min-width="210" show-overflow-tooltip />
          <RepoColumn prop="projectDesc" label="项目描述" min-width="140" show-overflow-tooltip />
          <RepoColumn prop="defaultBranch" label="默认分支" min-width="100" show-overflow-tooltip />
          <RepoColumn label="同步状态" width="96">
            <template #default="{ row }">
              <ElTag :type="statuses[row.syncStatus].type">{{ statuses[row.syncStatus].label }}</ElTag>
            </template>
          </RepoColumn>
          <RepoColumn label="最近同步时间" width="174">
            <template #default="{ row }">{{ syncTime(row.lastSyncTime) }}</template>
          </RepoColumn>
          <RepoColumn label="失败原因" min-width="124">
            <template #default="{ row }">
              <ElText v-if="row.failReason" type="danger">{{ row.failReason }}</ElText>
              <span v-else>—</span>
            </template>
          </RepoColumn>
        </template>
        <RepoColumn label="操作" :width="compact ? 66 : 156" fixed="right">
          <template #default="{ row }">
            <ElSpace :direction="compact ? 'vertical' : 'horizontal'">
              <ElButton link type="primary" :disabled="locked(row)" @click="sync(row)">同步</ElButton>
              <ElButton link type="primary" :disabled="locked(row)" @click="editor = { repo: row }">编辑</ElButton>
              <ElButton link type="danger" :disabled="locked(row)" @click="remove(row)">删除</ElButton>
            </ElSpace>
          </template>
        </RepoColumn>
      </ElTable>
      <ElRow v-if="!errorMessage || rows.length" class="toolbar" justify="space-between" align="middle">
        <ElText>共 {{ total }} 条</ElText>
        <ElPagination v-if="total > pageSize" background :current-page="page" :page-size="pageSize" :total="total"
          :disabled="loading || !!pending" :pager-count="5" :layout="compact ? 'prev, next' : 'prev, pager, next'"
          @current-change="loadPage" />
      </ElRow>
    </SectionCard>

    <CodeRepoDialog v-if="editor" :repo="editor.repo" @close="editor = undefined"
      @saved="editor.repo ? loadPage(1) : reset()" @refresh="loadPage(page)" />
  </div>
</template>

<style scoped>
.filters {
  display: flex;
  justify-content: space-between;
  align-items: end;
  gap: 12px;
}
.filters .el-form-item { margin: 0; min-width: 0; flex: 0 1 min(70%, 540px); }
.workbench--compact .el-card { --el-card-padding: 10px; }
.workbench--compact .filters .el-form-item { flex: 1; }
.workbench--compact .filters .el-button { padding-inline: 8px; }
.workbench--compact .el-table :deep(.cell) { overflow-wrap: anywhere; }
</style>
