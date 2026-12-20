<script setup lang="ts" generic="Row extends object, Id extends string | number, Form extends object, Payload">
/**
 * 【文件说明】按页面配置提供查询、表格、表单、历史和导入导出。
 * 【上游调用】SchemaManagementPage.vue
 * 【模块依赖】useManagementList、useEntityForm、EntityFormFields、Element Plus
 * 【应用场景】复用管理页操作流程，通过插槽补充业务概览。
 */
import type { FormInstance } from "element-plus";
import { computed, ref } from "vue";
import { useCompactScreen } from "@/composables/useCompactScreen";
import { useEntityForm } from "@/composables/useEntityForm";
import { useManagementList } from "@/composables/useManagementList";
import SectionCard from "@/components/SectionCard.vue";
import ImportExportDialog from "@/components/import-export/ImportExportDialog.vue";
import EntityFormActions from "./EntityFormActions.vue";
import EntityFormFields from "./EntityFormFields.vue";
import EntityHistoryList from "./EntityHistoryList.vue";
import SearchSelect from "./SearchSelect.vue";
import type { ManagementConfig } from "@/types/management";

const { config } = defineProps<{ config: ManagementConfig<Row, Id, Form, Payload> }>();
const compact = useCompactScreen();
const { draft, options, filteredRows, pagedRows, currentPage, pageSize, search, resetSearch } = useManagementList(
  config.rows,
  config.filters,
);
const { form, mode, selectedRow, selectedId, error, submitting, open, submit, remove, reloadAfterImport } =
  useEntityForm(config, resetSearch);
const formRef = ref<FormInstance>();
const readonly = computed(() => mode.value === "detail");
const submitDisabled = computed(() =>
  config.fields.some(
    (field) =>
      field.required &&
      field.type !== "display" &&
      field.type !== "checkbox" &&
      !String(form.value[field.key] ?? "").trim(),
  ),
);
async function validateAndSubmit() {
  if (readonly.value || submitDisabled.value || submitting.value) return;
  if (await formRef.value?.validate().catch(() => false)) await submit();
}
const pageTitle = computed(() => {
  if (mode.value === "history") return config.historyTitle ?? "更新记录";
  if (mode.value === "create") return "新建" + config.name;
  if (mode.value === "edit") return "编辑" + config.name;
  return config.name + "详情";
});
function displayValue(value: string | number | null | undefined) {
  return value == null || value === "" ? "-" : value;
}
</script>
<template>
  <div v-if="mode === 'list'" class="stack">
    <slot name="list-summary" />
    <ElCard class="filter-card">
      <ElForm class="filters" label-width="auto" @submit.prevent="search">
        <div class="filter-fields">
          <ElFormItem v-for="(field, i) in config.filters" :key="field.label" :label="field.label">
            <SearchSelect
              v-if="field.type === 'select'"
              v-model="draft[i]"
              :placeholder="field.placeholder ?? '请选择' + field.label"
              :options="options[i]"
            />
            <ElInput v-else v-model="draft[i]" :placeholder="field.placeholder ?? '请输入' + field.label" clearable />
          </ElFormItem>
        </div>
        <div class="filter-actions">
          <ElButton type="primary" native-type="submit">查询</ElButton>
          <ElButton @click="resetSearch">重置</ElButton>
        </div>
      </ElForm>
    </ElCard>
    <SectionCard :title="config.listTitle">
      <template #actions>
        <ElSpace wrap>
          <ImportExportDialog
            v-if="config.sheet"
            :sheet="config.sheet"
            :rows="filteredRows"
            :reload="reloadAfterImport"
          />
          <ElButton type="primary" @click="open('create')">新建</ElButton>
        </ElSpace>
      </template>
      <ElTable :data="pagedRows" :row-key="(row) => String(config.rowKey(row))" :empty-text="config.emptyText" stripe>
        <ElTableColumn
          v-for="column in config.columns"
          :key="column.header"
          :label="column.header"
          min-width="124"
          show-overflow-tooltip
        >
          <template #default="{ row }">{{ displayValue(column.getValue(row)) }}</template>
        </ElTableColumn>
        <ElTableColumn label="操作" :width="compact ? 84 : 164" fixed="right">
          <template #default="{ row }">
            <ElDropdown v-if="compact" trigger="click">
              <ElButton link type="primary">更多</ElButton>
              <template #dropdown>
                <ElDropdownMenu>
                  <ElDropdownItem @click="open('detail', row)">详情</ElDropdownItem>
                  <ElDropdownItem @click="open('edit', row)">编辑</ElDropdownItem>
                  <ElDropdownItem :disabled="!!config.deleteBlocked?.(row)" @click="remove(row)">
                    {{ config.deleteBlocked?.(row) || "删除" }}
                  </ElDropdownItem>
                </ElDropdownMenu>
              </template>
            </ElDropdown>
            <ElSpace v-else>
              <ElButton link type="primary" @click="open('detail', row)">详情</ElButton>
              <ElButton link type="primary" @click="open('edit', row)">编辑</ElButton>
              <ElTooltip
                :disabled="!config.deleteBlocked?.(row)"
                :content="config.deleteBlocked?.(row) || '当前不可删除'"
              >
                <span class="delete-trigger">
                  <ElButton link type="danger" :disabled="!!config.deleteBlocked?.(row)" @click="remove(row)">
                    删除
                  </ElButton>
                </span>
              </ElTooltip>
            </ElSpace>
          </template>
        </ElTableColumn>
      </ElTable>

      <ElRow v-if="filteredRows.length > pageSize" class="toolbar" justify="space-between" align="middle">
        <ElText>共 {{ filteredRows.length }} 条，每页 {{ pageSize }} 条</ElText>
        <ElPagination
          v-model:current-page="currentPage"
          background
          :size="compact ? 'small' : 'default'"
          :pager-count="5"
          :page-size="pageSize"
          :total="filteredRows.length"
          :layout="compact ? 'prev, next' : 'prev, pager, next'"
        />
      </ElRow>
    </SectionCard>
  </div>
  <SectionCard v-else :title="pageTitle">
    <template #actions>
      <ElSpace wrap>
        <ElButton :disabled="submitting" @click="open('list')">返回列表</ElButton>
        <ElButton v-if="readonly" type="primary" plain @click="mode = 'history'">查看更新记录</ElButton>
      </ElSpace>
    </template>
    <template v-if="mode === 'history'">
      <EntityHistoryList
        v-if="selectedId !== null"
        :entity-id="selectedId"
        :load-history="config.api.history"
        :empty-text="config.historyEmptyText"
      />
    </template>
    <template v-else>
      <ElText v-if="readonly" type="info">修改时间：{{ selectedRow ? config.updatedAt(selectedRow) : "-" }}</ElText>
      <ElAlert v-if="error" :title="error" type="error" :closable="false" show-icon />
      <ElForm
        ref="formRef"
        :model="form"
        :disabled="readonly || submitting"
        class="form-grid"
        label-position="top"
        @submit.prevent="validateAndSubmit"
      >
        <EntityFormFields
          v-model="form"
          :fields="config.fields"
          :readonly="readonly"
          :editing="mode === 'edit'"
          :submitting="submitting"
        />
      </ElForm>
      <EntityFormActions
        v-if="!readonly"
        :disabled="submitDisabled"
        :loading="submitting"
        :loading-text="mode === 'create' ? '提交中...' : '保存中...'"
        :on-submit="validateAndSubmit"
        :submit-text="mode === 'create' ? '提交' : '保存'"
      />
    </template>
  </SectionCard>
</template>
<style scoped>
.filters {
  display: grid;
  grid-template-columns: 70% 1fr;
  align-items: start;
  gap: 12px;
}
.filter-fields {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
}
.filters .el-form-item {
  margin: 0;
  min-width: 0;
}
.filter-actions {
  display: flex;
  grid-area: 1 / 2;
  justify-self: end;
}
.delete-trigger {
  display: inline-flex;
}
@media (max-width: 1160px) {
  .filter-fields {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (max-width: 900px) {
  .filters {
    grid-template-columns: minmax(0, 1fr) max-content;
  }
  .filter-fields {
    display: contents;
  }
  .filter-fields .el-form-item:not(:first-child) {
    grid-column: 1 / -1;
  }
}
@media (max-width: 480px) {
  .filter-card {
    --el-card-padding: 10px;
  }
  .filters {
    column-gap: 6px;
  }
  .filter-actions .el-button {
    padding-inline: 6px;
  }
  .filter-actions .el-button + .el-button {
    margin-left: 4px;
  }
}
@media (max-width: 425px) {
  .filter-fields .el-form-item:first-child {
    flex-direction: column;
  }
  .filter-actions {
    align-self: end;
  }
}
</style>
