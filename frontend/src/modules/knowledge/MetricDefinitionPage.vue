<script setup lang="ts">
/**
 * 【页面名称】指标体系
 * 【页面路径】知识库->指标体系
 * 【页面业务场景描述】开发报表时，核对指标的业务含义和计算规则，统一统计口径。
 */

import { metrics } from "@/modules/knowledge/api/knowledge";
import SchemaManagementPage from "@/shared/components/entity/SchemaManagementPage.vue";
import { useResource } from "@/shared/composables/useResource";
import type { MetricDefinition } from "@/modules/knowledge/types";
import { uniqueOptions } from "@/shared/utils/formOptions";
import { useKnowledgeConfig, type KnowledgeConfig } from "./useKnowledgeConfig";
import { metricSheet } from "./knowledgeImportExport";

const { data: rows, refresh } = useResource(metrics.list, []);
const { company, projects, metadata, defaults } = useKnowledgeConfig("指标");
const page: KnowledgeConfig<MetricDefinition> = {
  refresh,
  api: metrics,
  sheet: metricSheet,
  rows: () => rows.value,
  ...defaults,
  actionLabel: "指标定义",
  listTitle: "指标体系列表",
  deleteMessage: (row) => `确认删除指标“${row.metric_name}”吗？`,
  titleKey: "metric_name",
  fields: {
    ...metadata,
    metric_code: { label: "指标英文名", required: true },
    metric_name: { label: "中文名", required: true },
    field_type: {
      label: "字段属性",
      required: true,
      initial: "指标",
      // 保留历史数据中的自定义字段属性。
      get options() {
        return uniqueOptions(["指标", "维度", ...rows.value.map((row) => row.field_type)]);
      },
    },
    metric_category: {
      label: "指标大类",
      required: true,
      initial: "规模指标",
      options: ["规模指标", "转化指标", "效率指标", "质量指标", "其他"],
    },
    company_name: company,
    project_ids: projects,
    definition: { label: "业务描述", type: "textarea", required: true },
    calculation_rule: { label: "技术口径", type: "textarea", required: true },
    note: { label: "备注", type: "textarea" },
    business_domain: { hidden: true, initial: "交易" },
    time_granularity: { hidden: true, initial: "日" },
    unit: { hidden: true, initial: null },
  },
  filters: ["metric_code", "metric_name", "field_type", "metric_category"],
  columns: ["metric_code", "metric_name", "field_type", "metric_category", "definition", "calculation_rule", "note"],
  unique: [
    { keys: ["company_name", "metric_code"], message: "同范围下指标英文名已存在" },
    { keys: ["company_name", "metric_name"], message: "同范围下中文名已存在" },
  ],
};
</script>
<template>
  <SchemaManagementPage :page="page" />
</template>
