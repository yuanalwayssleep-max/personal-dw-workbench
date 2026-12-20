<script setup lang="ts">
/**
 * 【页面名称】环境管理
 * 【页面路径】系统设置->环境管理
 * 【页面业务场景描述】为项目配置查询环境时，填写查询入口、数据库方言和网络访问方式。
 */

import { environments } from "@/api/settings";
import SchemaManagementPage from "@/components/entity/SchemaManagementPage.vue";
import { useCompanyFields } from "@/composables/useCompanyFields";
import { useWorkspaceStore } from "@/stores/workspace";
import type { Environment } from "@/types/api";
import type { EntitySchema } from "@/types/entitySchema";
import { textColumn } from "@/utils/tableColumns";

const workspace = useWorkspaceStore();
function linkedProjects(row: Environment) {
  // 项目保存关联关系，环境页按环境 ID 反查同公司的项目。
  return workspace.managedProjects.filter(
    (p) => p.companyName === row.company_name && p.environmentIds.includes(row.id),
  );
}
type EnvironmentPayload = { environment: Environment; projectIds: string[] };

const { companyField, projectField } = useCompanyFields("关联项目", "当前公司暂无项目，请先去项目管理新增。");
type EnvironmentForm = Omit<Environment, "id" | "created_at" | "updated_at" | "is_active"> & {
  project_ids: string[];
  project_names: string[];
};
const page: EntitySchema<Environment, number, EnvironmentForm, EnvironmentPayload> = {
  name: "环境",
  listTitle: "环境数据列表",
  emptyText: "未查询到匹配的环境数据。",
  emptyAsNull: true,
  titleKey: "environment_name",
  api: {
    ...environments,
    create: ({ environment, projectIds }) => environments.create(environment, projectIds),
    update: (id, { environment, projectIds }) => environments.update(id, environment, projectIds),
  },
  rows: () => workspace.managedEnvironments,
  rowKey: (row) => row.id,
  updatedAt: (row) => row.updated_at,

  fields: {
    company_name: companyField,
    environment_code: { label: "环境编码", required: true, lockOnEdit: true },
    environment_name: { label: "环境名称", required: true },
    environment_type: { label: "环境类型", required: true, initial: "系统", options: ["系统", "数据库连接"] },
    account_name: { label: "账号", placeholder: "请输入账号" },
    account_password: { label: "密码", type: "password", placeholder: "请输入密码" },
    query_portal_url: { label: "查询入口 URL", type: "link", fullWidth: true, placeholder: "请输入环境查询页面地址" },
    dialect: { label: "数据库", required: true, initial: "Hive", options: ["Hive", "Doris", "MySQL", "ClickHouse"] },
    network_mode: {
      label: "网络方式",
      required: true,
      initial: "内网访问",
      options: ["内网访问", "平台访问", "代理访问"],
    },
    timezone: { label: "时区", required: true, initial: "Asia/Shanghai" },
    project_ids: { ...projectField, read: (row) => linkedProjects(row).map((p) => p.id) },
    project_names: { hidden: true, initial: [], read: (row) => linkedProjects(row).map((p) => p.name) },
    description: { label: "说明", type: "textarea" },
  },
  filters: ["company_name", "environment_name", "environment_type", "network_mode"],
  columns: [
    textColumn("公司名称", (row) => row.company_name),
    "environment_name",
    "environment_type",
    "dialect",
    "network_mode",
  ],
  unique: [
    { keys: ["environment_code"], message: "环境编码已存在" },
    { keys: ["company_name", "environment_name"], message: "同公司下环境名称已存在" },
  ],
  payload({ project_ids, project_names: _names, ...values }, row) {
    const now = new Date().toISOString();
    return {
      projectIds: project_ids,
      environment: {
        ...values,
        id: row?.id ?? Date.now(),
        is_active: row?.is_active ?? true,
        created_at: row?.created_at ?? now,
        updated_at: now,
      },
    };
  },
  deleteMessage: (row) => {
    const count = linkedProjects(row).length;
    const relationTip = count
      ? `该环境当前关联 ${count} 个项目，删除后会一并解绑这些关联。`
      : "该环境当前没有关联项目。";
    const riskTip = "如果该环境下仍有 SQL 资产、运行记录、问题单或知识记录，系统会禁止删除。";

    return `确认删除环境“${row.environment_name}”吗？

${relationTip}
${riskTip}`;
  },
};
</script>
<template>
  <ElSkeleton v-if="workspace.loading && !workspace.managedEnvironments.length" animated />
  <SchemaManagementPage v-else :page="page" />
</template>
