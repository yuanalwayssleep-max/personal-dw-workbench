<script setup lang="ts">
/**
 * 【页面名称】公司管理
 * 【页面路径】系统设置->公司管理
 * 【页面业务场景描述】接入新公司时，登记公司名称和网络访问方式。
 */

import { companies } from "@/app/api/settings";
import { useAuthStore } from "@/app/stores/auth";
import SchemaManagementPage from "@/shared/components/entity/SchemaManagementPage.vue";
import { useCompanyManagement } from "@/app/composables/useWorkspaceOptions";
import type { ManagedCompany } from "@/app/types";
import type { EntitySchema } from "@/shared/types/entitySchema";
import { textColumn } from "@/shared/utils/tableColumns";

const auth = useAuthStore();
const workspace = useCompanyManagement();

type CompanyForm = { companyName: string; networkMode: string; note: string };
const page: EntitySchema<ManagedCompany, string, CompanyForm> = {
  name: "公司",
  can: action => auth.can(`company.${action}`),
  listTitle: "公司数据列表",
  emptyText: "未查询到匹配的公司数据。",
  api: companies,
  refresh: workspace.refresh,
  rows: workspace.rows,
  // 公司更名时，请求路径使用原名称，提交内容使用新名称。
  rowKey: (row) => row.companyName,
  updatedAt: (row) => row.updatedAt,
  titleKey: "companyName",
  fields: {
    companyName: { label: "公司名称", required: true },
    networkMode: {
      label: "网络方式",
      required: true,
      options: ["内网访问", "平台访问", "代理访问"],
      // 表单单选，筛选和表格仍需覆盖公司关联的全部网络方式。
      initial: "内网访问",
      read: (row) => row.networkModes[0],
      display: (row) => row.networkModes.join(" / ") || "未配置",
    },
    note: { label: "备注", type: "textarea" },
  },
  filters: ["companyName", { label: "网络方式", type: "select", value: (row) => row.networkModes }],
  columns: [
    "companyName",
    textColumn("项目数量", (row) => row.projectCount),
    textColumn("环境数量", (row) => row.environmentCount),
    "networkMode",
    textColumn("关联项目", (row) => row.projectNames.join("、") || "暂无项目"),
  ],
  unique: [{ keys: ["companyName"], message: "公司名称已存在" }],
  payload({ companyName, networkMode, note }, row) {
    return {
      ...(row ?? { projectCount: 0, environmentCount: 0, projectNames: [], updatedAt: new Date().toISOString() }),
      companyName,
      networkModes: [networkMode],
      note,
    };
  },
  deleteBlocked: (row) =>
    row.projectCount > 0 || row.environmentCount > 0
      ? `公司“${row.companyName}”下仍有 ${row.projectCount} 个项目、${row.environmentCount} 个环境，不能删除。`
      : undefined,
};
</script>
<template>
  <SchemaManagementPage :page="page" />
</template>
