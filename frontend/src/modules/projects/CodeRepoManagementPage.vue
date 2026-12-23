<script setup lang="ts">
/**
 * 【页面名称】代码仓库
 * 【页面路径】项目管理->代码仓库
 * 【页面业务场景描述】管理已登记的仓库，手动同步代码并查看最近同步时间和失败原因。
 */
import ResizableTable from "@/shared/components/ResizableTable.vue";
import { useAuthStore } from "@/app/stores/auth";
import ManagementFilters from "@/shared/components/entity/ManagementFilters.vue";
import ManagementPagination from "@/shared/components/entity/ManagementPagination.vue";
import { ref } from "vue";
import { ElTableColumn } from "element-plus";
import type { CodeRepo } from "./api/codeRepo";
import SectionCard from "@/shared/components/SectionCard.vue";
import { useCompactScreen } from "@/shared/composables/useCompactScreen";
import CodeRepoDialog from "./CodeRepoDialog.vue";
import { useCodeRepos } from "./useCodeRepos";

const auth = useAuthStore();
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
    <ManagementFilters :disabled="!!pending" :loading="loading" @search="search" @reset="reset">
      <ElFormItem label="仓库地址">
        <ElInput v-model="keyword" clearable placeholder="请输入仓库地址关键词" maxlength="512"
          @input="value => !value && appliedKeyword && reset()" />
      </ElFormItem>
    </ManagementFilters>

    <SectionCard title="代码仓库">
      <template #actions>
        <ElButton type="primary" :disabled="!!pending" v-if="auth.can('repo.create')" @click="editor = {}">新增仓库</ElButton>
      </template>
      <ElAlert v-if="errorMessage" type="error" :title="errorMessage" :closable="false" show-icon>
        <ElButton link type="primary" :disabled="!!pending" @click="loadPage(page)">重试</ElButton>
      </ElAlert>
      <ResizableTable v-if="!errorMessage || rows.length" v-loading="loading" :data="rows" row-key="id" stripe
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
          <RepoColumn prop="projectDesc" label="仓库名称" min-width="140" show-overflow-tooltip />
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
        <RepoColumn v-if="auth.can('repo.update') || auth.can('repo.delete') || auth.can('repo.sync')" label="操作" :resizable="false" :width="compact ? 66 : 156" fixed="right">
          <template #default="{ row }">
            <ElSpace :direction="compact ? 'vertical' : 'horizontal'">
              <ElButton link type="primary" :disabled="locked(row)" v-if="auth.can('repo.sync')" @click="sync(row)">同步</ElButton>
              <ElButton link type="primary" :disabled="locked(row)" v-if="auth.can('repo.update')" @click="editor = { repo: row }">编辑</ElButton>
              <ElButton link type="danger" :disabled="locked(row)" v-if="auth.can('repo.delete')" @click="remove(row)">删除</ElButton>
            </ElSpace>
          </template>
        </RepoColumn>
      </ResizableTable>
      <ElRow v-if="!errorMessage || rows.length" class="toolbar" justify="space-between" align="middle">
        <ElText>共 {{ total }} 条</ElText>
        <ManagementPagination :page="page" :page-size="pageSize" :total="total"
          :disabled="loading || !!pending" @change="loadPage" />
      </ElRow>
    </SectionCard>

    <CodeRepoDialog v-if="editor" :repo="editor.repo" @close="editor = undefined"
      @saved="editor.repo ? loadPage(1) : reset()" @refresh="loadPage(page)" />
  </div>
</template>

<style scoped>
.workbench--compact .el-card { --el-card-padding: 10px; }
.workbench--compact .el-table :deep(.cell) { overflow-wrap: anywhere; }
</style>
