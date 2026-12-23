<script setup lang="ts">
/**
 * 【页面名称】项目列表
 * 【页面路径】项目管理->项目列表
 * 【页面业务场景描述】维护项目基本信息，可选绑定有权查看的代码仓库，展示已有查询环境。
 */

import { computed } from "vue";
import { useProjectScope } from "@/app/composables/useProjectScope";
import { useResource } from "@/shared/composables/useResource";
import { codeRepoApi } from "./api/codeRepo";
import { projects } from "@/app/api/settings";
import { useAuthStore } from "@/app/stores/auth";
import SchemaManagementPage from "@/shared/components/entity/SchemaManagementPage.vue";
import { useProjectManagement } from "@/app/composables/useWorkspaceOptions";
import type { WorkspaceProject } from "@/app/types";
import type { EntitySchema } from "@/shared/types/entitySchema";
import { textColumn } from "@/shared/utils/tableColumns";

const auth = useAuthStore();
const workspace = useProjectManagement();
const scope = useProjectScope();
const canReadRepos = auth.can("repo.read");
const repos = useResource(codeRepoApi.options, [], canReadRepos);
const repoOptions = computed(() => repos.data.value.map(repo => ({
  value: String(repo.id),
  label: repo.projectDesc ? `${repo.projectDesc}（${repo.repoUrl}）` : repo.repoUrl,
})));

function linkedEnvironments(row: WorkspaceProject) {
  return workspace.managedEnvironments.filter(
    (item) => item.company_name === row.companyName && row.environmentIds.includes(item.id),
  );
}
function networkModes(row: WorkspaceProject) {
  return [...new Set(linkedEnvironments(row).map((env) => env.network_mode))].join(" / ") || "未关联";
}

type ProjectForm = Pick<WorkspaceProject, "name" | "companyName" | "description"> & { repoId: string };
const page: EntitySchema<WorkspaceProject, string, ProjectForm> = {
  name: "项目",
  can: action => auth.can(`project.${action}`),
  listTitle: "项目数据列表",
  emptyText: "未查询到匹配的项目数据。",
  api: projects,
  refresh: workspace.refresh,
  rows: workspace.rows,
  rowKey: (row) => row.id,
  updatedAt: (row) => row.updatedAt,
  titleKey: "name",
  fields: {
    name: { label: "项目名称", required: true },
    companyName: { hidden: true, get initial() { return scope.activeCompanyName; } },
    repoId: canReadRepos ? {
      label: "项目代码仓库",
      emptyLabel: "不绑定",
      clearable: true,
      filterable: true,
      read: row => String(row.repoId ?? ""),
      get options() { return repoOptions.value; },
    } : { hidden: true, initial: "", read: () => "" },
    description: { label: "项目描述", type: "textarea" },
  },
  filters: ["name", { label: "所属公司", type: "select", value: row => row.companyName }],
  columns: [
    "name", textColumn("所属公司", row => row.companyName),
    textColumn("关联查询环境", row => String(linkedEnvironments(row).length)), textColumn("网络方式", networkModes), "description",
  ],
  unique: [{ keys: ["companyName", "name"], message: "同公司下项目名称已存在" }],
  validate(form) {
    if (!form.companyName) return "请先在公司管理中创建公司";
    return null;
  },
  payload(form, row) {
    const { repoId, ...basic } = form;
    return {
      ...basic,
      companyName: row?.companyName ?? form.companyName,
      environmentIds: row?.environmentIds ?? [],
      id: row?.id ?? "proj-" + Date.now(),
      updatedAt: row?.updatedAt ?? new Date().toISOString(),
      ...(canReadRepos && repoId !== String(row?.repoId ?? "") ? { repoId: repoId ? Number(repoId) : null } : {}),
    };
  },
  deleteMessage: (row) => {
    const count = linkedEnvironments(row).length;
    const relationTip = count
      ? `该项目当前关联 ${count} 个环境，删除后会一并解绑这些关联。`
      : "该项目当前没有关联环境。";
    return `确认删除项目“${row.name}”吗？\n\n${relationTip}`;
  },
};
</script>
<template>
  <SchemaManagementPage :page="page" dialog-mode :create-disabled="!scope.activeCompanyName">
    <template #form-extra>
      <ElAlert v-if="repos.error.value" class="full-width" type="warning" title="仓库选项加载失败" :closable="false">
        <ElButton link type="primary" @click="repos.refresh()">重试</ElButton>
      </ElAlert>
    </template>
  </SchemaManagementPage>
</template>
