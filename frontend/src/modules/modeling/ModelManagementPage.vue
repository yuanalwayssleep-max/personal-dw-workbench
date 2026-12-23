<script setup lang="ts">
/**
 * 【页面名称】模型管理
 * 【页面路径】模型开发->模型管理
 * 【页面业务场景描述】新建数仓模型时，登记所属项目、库表名称和分层信息。
 */

import { computed } from "vue";
import { useResource } from "@/shared/composables/useResource";
import { models } from "@/modules/modeling/api/modeling";
import SchemaManagementPage from "@/shared/components/entity/SchemaManagementPage.vue";
import { useCompanyFields } from "@/app/composables/useCompanyFields";
import { useProjectScope } from "@/app/composables/useProjectScope";
import { useWorkspaceOptions } from "@/app/composables/useWorkspaceOptions";
import type { WarehouseModel } from "@/modules/modeling/types";
import type { EntitySchema } from "@/shared/types/entitySchema";
import { textColumn } from "@/shared/utils/tableColumns";
import { modelSheet } from "./modelImportExport";

const workspace = useProjectScope();
const workspaceOptions = useWorkspaceOptions();
const layerOptions = ["ODS", "DWD", "DWS", "ADS", "DIM"];
const modelTypeOptions = ["明细表", "汇总表", "宽表", "指标表", "维表"];
const storageTypeOptions = ["Hive", "Doris", "MySQL", "接口"];
const statusOptions = ["草稿", "开发中", "已发布", "已停用"];
const scheduleOptions = ["实时", "小时", "天", "周"];
const refreshModeOptions = ["增量", "全量", "拉链"];
const { companyField, projectField } = useCompanyFields("所属项目", "当前公司下暂无项目可选。", { required: true });
const { data: rows, refresh } = useResource(models.list, []);

// 概览统计全部模型，列表筛选只影响表格和导出结果。
const overview = computed(() => {
  const publishedCount = rows.value.filter((item) => item.status === "已发布").length;
  const developingCount = rows.value.filter((item) => item.status === "开发中").length;
  const layerCount = new Set(rows.value.map((item) => item.model_data_domain).filter(Boolean)).size;
  const subjectCount = new Set(rows.value.map((item) => item.model_business_domain).filter(Boolean)).size;
  const latestModel = rows.value.reduce<WarehouseModel | null>(
    (latest, item) => (!latest || item.updated_at > latest.updated_at ? item : latest),
    null,
  );

  return {
    totalCount: rows.value.length,
    publishedCount,
    developingCount,
    layerCount,
    subjectCount,
    latestModel,
  };
});

type ModelForm = Omit<
  WarehouseModel,
  "id" | "layer" | "subject_domain" | "model_type" | "tags" | "created_at" | "updated_at"
> & { tags: string };

const page: EntitySchema<WarehouseModel, number, ModelForm> = {
  name: "模型",
  listTitle: "模型列表",
  titleKey: "model_name",
  api: models,
  refresh,
  historyTitle: "变更记录",
  historyEmptyText: "当前模型还没有变更记录。",
  sheet: () => modelSheet(workspace, () => rows.value),
  rows: () => rows.value,
  rowKey: (row) => row.id,
  updatedAt: (row) => row.updated_at,
  fields: {
    company_name: companyField,
    project_ids: projectField,
    project_names: { hidden: true, initial: [] },
    model_code: { label: "模型英文名", required: true },
    model_name: { label: "模型中文名", required: true },
    model_database_name: { label: "模型库名", required: true, read: (row) => row.model_database_name || "-" },
    model_table_name: { label: "模型表名", required: true, read: (row) => row.model_table_name || row.table_name },
    model_business_domain: { label: "模型业务域", required: true },
    model_data_domain: { label: "模型数据域", required: true, options: layerOptions },
    model_layer: { label: "模型分层", required: true, initial: "明细表", options: modelTypeOptions },
    storage_type: { label: "存储类型", initial: "Hive", options: storageTypeOptions },
    table_name: {
      type: "display",
      label: "完整表名",
      value: (form, readonly) =>
        readonly
          ? form.table_name
          : (form.model_database_name || "-") + (form.model_table_name ? "." + form.model_table_name : ""),
    },
    table_description: { label: "表描述", type: "textarea" },
    // 只有新建模型默认按 dt 分区，编辑时保留未分区状态。
    partition_field: { label: "分区字段", initial: "dt", read: (row) => row.partition_field ?? "" },
    owner: { label: "负责人", initial: "当前用户" },
    status: { label: "状态", initial: "草稿", options: statusOptions },
    schedule_cycle: { label: "调度周期", initial: "天", options: scheduleOptions },
    refresh_mode: { label: "刷新方式", initial: "增量", options: refreshModeOptions },
    core_metric: { label: "核心指标", type: "textarea" },
    tags: {
      label: "标签",
      fullWidth: true,
      placeholder: "多个标签用顿号或逗号分隔",
      read: (row) => row.tags.join("、"),
    },
    remark: { label: "备注", type: "textarea" },
  },
  filters: [
    { label: "模型名称", placeholder: "请输入中文或英文", value: (row) => [row.model_code, row.model_name] },
    { label: "分层", type: "select", options: layerOptions, value: (row) => row.model_data_domain },
    { label: "主题域", type: "select", match: "contains", value: (row) => row.model_business_domain },
    { label: "状态", type: "select", options: statusOptions, value: (row) => row.status },
  ],

  columns: [
    "model_name",
    "model_database_name",
    "model_table_name",
    "model_business_domain",
    "model_data_domain",
    "model_layer",
    textColumn("数据库类型", (row) => row.storage_type),
  ],
  unique: [{ keys: ["model_code"], message: "模型英文名已存在" }],
  payload(form, row) {
    const now = new Date().toISOString();
    return {
      ...form,
      id: row?.id ?? Date.now(),
      project_names: workspaceOptions.managedProjects
        .filter((item) => form.project_ids.includes(item.id))
        .map((item) => item.name),
      // layer 表示 ODS、DWD 等数仓层级，model_layer 和 model_type 表示明细表等表类型。
      layer: form.model_data_domain,
      subject_domain: form.model_business_domain,
      model_type: form.model_layer,
      table_name: form.model_database_name + "." + form.model_table_name,
      partition_field: form.partition_field || null,
      owner: form.owner || "当前用户",
      tags: form.tags
        .split(/[、,，]/)
        .map((item) => item.trim())
        .filter(Boolean),
      core_metric: form.core_metric || null,
      remark: form.remark || null,
      created_at: row?.created_at ?? now,
      updated_at: now,
    };
  },
};
</script>
<template>
  <SchemaManagementPage :page="page">
    <template #list-summary>
      <ElCard header="模型概览">
        <ElRow :gutter="16">
          <ElCol :xs="12" :sm="4"><ElStatistic title="模型总数" :value="overview.totalCount" /></ElCol>
          <ElCol :xs="12" :sm="4"><ElStatistic title="已发布" :value="overview.publishedCount" /></ElCol>
          <ElCol :xs="12" :sm="4"><ElStatistic title="开发中" :value="overview.developingCount" /></ElCol>
          <ElCol :xs="12" :sm="4"><ElStatistic title="分层数量" :value="overview.layerCount" /></ElCol>
          <ElCol :xs="12" :sm="4"><ElStatistic title="主题域数量" :value="overview.subjectCount" /></ElCol>
          <ElCol :xs="12" :sm="4">
            <ElText type="info">最近更新</ElText>
            <div class="multiline">
              {{
                overview.latestModel
                  ? `${overview.latestModel.model_name} · ${overview.latestModel.model_data_domain}`
                  : "暂无模型"
              }}
            </div>
          </ElCol>
        </ElRow>
      </ElCard>
    </template>
  </SchemaManagementPage>
</template>
