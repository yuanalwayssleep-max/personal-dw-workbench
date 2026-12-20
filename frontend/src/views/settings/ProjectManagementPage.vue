<script setup lang="ts">
/**
 * 【页面名称】项目管理
 * 【页面路径】系统设置->项目管理
 * 【页面业务场景描述】新建项目时，指定所属公司并关联可用的查询环境。
 */

import { projects } from "@/api/settings";
import SchemaManagementPage from "@/components/entity/SchemaManagementPage.vue";
import { useWorkspaceStore } from "@/stores/workspace";
import type { WorkspaceProject } from "@/types/api";
import type { EntitySchema } from "@/types/entitySchema";
import { textColumn } from "@/utils/tableColumns";

const workspace = useWorkspaceStore();
function linkedEnvironments(row: WorkspaceProject) {
  return workspace.managedEnvironments.filter(
    (item) => item.company_name === row.companyName && row.environmentIds.includes(item.id),
  );
}
function networkModes(row: WorkspaceProject) {
  return [...new Set(linkedEnvironments(row).map((env) => env.network_mode))].join(" / ") || "未关联";
}

type ProjectForm = Pick<WorkspaceProject, "name" | "companyName" | "description" | "environmentIds">;
const choices = (form: ProjectForm) => workspace.managedEnvironments.filter((e) => e.company_name === form.companyName);
const page: EntitySchema<WorkspaceProject, string, ProjectForm> = {
  name: "项目",
  listTitle: "项目数据列表",
  emptyText: "未查询到匹配的项目数据。",
  api: projects,
  rows: () => workspace.managedProjects,
  rowKey: (row) => row.id,
  updatedAt: (row) => row.updatedAt,
  titleKey: "name",
  fields: {
    name: { label: "项目名称", required: true },
    companyName: {
      label: "所属公司",
      required: true,
      get initial() {
        return workspace.companyOptions[0] ?? "";
      },
      get options() {
        return workspace.companyOptions;
      },
      onChange(form) {
        // 改选公司时只保留新公司下的环境。
        const ids = new Set(choices(form).map((env) => env.id));
        form.environmentIds = form.environmentIds.filter((id) => ids.has(id));
      },
    },
    environmentIds: {
      label: "关联环境",
      type: "checkbox",
      options: (form) => choices(form).map((env) => ({ value: env.id, label: env.environment_name })),
      emptyText: () => "当前公司暂无环境，请先去环境管理新增。",
      display: (row) => String(linkedEnvironments(row).length),
    },
    description: { label: "项目说明", type: "textarea" },
  },
  filters: ["name", "companyName"],
  columns: ["name", "companyName", "environmentIds", textColumn("网络方式", networkModes), "description"],
  unique: [{ keys: ["companyName", "name"], message: "同公司下项目名称已存在" }],
  payload(form, row) {
    return { ...form, id: row?.id ?? "proj-" + Date.now(), updatedAt: row?.updatedAt ?? new Date().toISOString() };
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
  <SchemaManagementPage :page="page" />
</template>
