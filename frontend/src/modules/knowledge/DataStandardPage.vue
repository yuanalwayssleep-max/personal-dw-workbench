<script setup lang="ts">
/**
 * 【页面名称】规范标准
 * 【页面路径】知识库->规范标准
 * 【页面业务场景描述】设计数仓表时，查阅适用的命名规范和正反例，核对表名是否合规。
 */

import { standards } from "@/modules/knowledge/api/knowledge";
import SchemaManagementPage from "@/shared/components/entity/SchemaManagementPage.vue";
import { useResource } from "@/shared/composables/useResource";
import type { KnowledgeStandard } from "@/modules/knowledge/types";
import { useKnowledgeConfig, type KnowledgeConfig } from "./useKnowledgeConfig";
import { standardSheet } from "./knowledgeImportExport";

const { data: rows, refresh } = useResource(standards.list, []);
const { company, projects, metadata, defaults } = useKnowledgeConfig("标准");
const page: KnowledgeConfig<KnowledgeStandard> = {
  refresh,
  api: standards,
  sheet: standardSheet,
  rows: () => rows.value,
  ...defaults,
  actionLabel: "规范标准",
  listTitle: "规范数据列表",
  titleKey: "standard_name",
  fields: {
    ...metadata,
    standard_name: { label: "标准名称", required: true },
    standard_type: {
      label: "规范类型",
      required: true,
      initial: "命名规范",
      options: ["命名规范", "分层规范", "建模规范", "建表规范", "字段规范", "开发流程规范", "发布规范", "其他"],
    },
    company_name: company,
    status: { label: "状态", required: true, initial: "生效中", options: ["生效中", "已废弃"] },
    project_ids: projects,
    rule_content: { label: "规则内容", type: "textarea", required: true },
    positive_example: { label: "正确示例", type: "textarea" },
    negative_example: { label: "错误示例", type: "textarea" },
    note: { label: "备注", type: "textarea" },
  },
  filters: ["standard_name", "standard_type", "status"],
  columns: ["standard_name", "standard_type", "company_name", "project_ids", "status"],
  unique: [{ keys: ["company_name", "standard_name", "standard_type"], message: "同范围下标准名称和规范类型已存在" }],
};
</script>
<template>
  <SchemaManagementPage :page="page" />
</template>
