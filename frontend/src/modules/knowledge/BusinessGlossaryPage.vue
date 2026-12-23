<script setup lang="ts">
/**
 * 【页面名称】业务口径
 * 【页面路径】知识库->业务口径
 * 【页面业务场景描述】不同报表的统计结果有差异时，核对业务定义、统计范围和数据来源。
 */

import { glossaries } from "@/modules/knowledge/api/knowledge";
import SchemaManagementPage from "@/shared/components/entity/SchemaManagementPage.vue";
import { useResource } from "@/shared/composables/useResource";
import type { BusinessGlossary } from "@/modules/knowledge/types";
import { useKnowledgeConfig, type KnowledgeConfig } from "./useKnowledgeConfig";
import { glossarySheet } from "./knowledgeImportExport";

const { data: rows, refresh } = useResource(glossaries.list, []);
const { company, projects, metadata, defaults } = useKnowledgeConfig("口径");
const page: KnowledgeConfig<BusinessGlossary> = {
  refresh,
  api: glossaries,
  sheet: glossarySheet,
  rows: () => rows.value,
  ...defaults,
  actionLabel: "业务口径",
  listTitle: "业务口径列表",
  titleKey: "glossary_name",
  fields: {
    ...metadata,
    glossary_name: { label: "口径名称", required: true },
    business_domain: {
      label: "业务域",
      required: true,
      initial: "线索",
      options: ["线索", "用户", "交易", "投放", "内容", "经营", "其他"],
    },
    company_name: company,
    project_ids: projects,
    definition: { label: "口径定义", type: "textarea", required: true },
    statistical_scope: { label: "统计范围", type: "textarea" },
    data_source: { label: "数据来源", type: "textarea" },
    note: { label: "备注", type: "textarea" },
  },
  filters: ["glossary_name", "business_domain", "company_name"],
  columns: ["glossary_name", "business_domain", "company_name", "project_ids", "data_source"],
  unique: [{ keys: ["company_name", "glossary_name"], message: "同范围下口径名称已存在" }],
};
</script>
<template>
  <SchemaManagementPage :page="page" />
</template>
