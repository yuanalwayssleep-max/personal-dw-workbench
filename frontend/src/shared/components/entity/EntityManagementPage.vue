<script setup lang="ts" generic="Row extends object, Id extends string | number, Form extends object, Payload">
/**
 * 【文件说明】按页面配置提供查询、首列升序表格、表单、历史和导入导出。
 * 【上游调用】SchemaManagementPage.vue
 * 【模块依赖】ManagementDialog、ManagementFilters、useManagementList、useEntityForm、EntityFormFields、Element Plus
 * 【应用场景】按配置使用弹窗或整页展示表单、详情和更新记录，通过插槽补充业务概览和自定义字段。
 */
import ResizableTable from "@/shared/components/ResizableTable.vue";
import ManagementPagination from "@/shared/components/entity/ManagementPagination.vue";
import type { FormInstance } from "element-plus";
import { computed, ref } from "vue";
import { useCompactScreen } from "@/shared/composables/useCompactScreen";
import { useEntityForm } from "@/shared/composables/useEntityForm";
import { useManagementList } from "@/shared/composables/useManagementList";
import SectionCard from "@/shared/components/SectionCard.vue";
import ImportExportDialog from "@/shared/components/import-export/ImportExportDialog.vue";
import EntityFormActions from "./EntityFormActions.vue";
import EntityFormFields from "./EntityFormFields.vue";
import EntityHistoryList from "./EntityHistoryList.vue";
import SearchSelect from "./SearchSelect.vue";
import ManagementDialog from "./ManagementDialog.vue";
import ManagementFilters from "./ManagementFilters.vue";
import type { ManagementConfig } from "@/shared/types/management";

const { config, createDisabled, dialogMode } = defineProps<{
  config: ManagementConfig<Row, Id, Form, Payload>;
  createDisabled?: boolean;
  dialogMode?: boolean;
}>();
const can = config.can ?? (() => true);
const compact = useCompactScreen();
const { draft, options, filteredRows, pagedRows, currentPage, pageSize, search, resetSearch } = useManagementList(
  config.rows,
  config.filters,
  config.columns[0],
);
const { form, mode, selectedRow, selectedId, error, submitting, open, submit, remove, reloadAfterImport } =
  useEntityForm(config, resetSearch);
function closeDialog() {
  if (dialogMode && !submitting.value) mode.value = "list";
}
const formRef = ref<FormInstance>();
const readonly = computed(() => mode.value === "detail");
function updateForm(values: Partial<Form>) {
  form.value = { ...form.value, ...values };
}
const submitDisabled = computed(() =>
  (mode.value === "create" && createDisabled) ||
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
  <div v-if="mode === 'list' || dialogMode" class="stack">
    <slot name="list-summary" />
    <ManagementFilters @search="search" @reset="resetSearch">
      <ElFormItem v-for="(field, i) in config.filters" :key="field.label" :label="field.label">
        <SearchSelect
          v-if="field.type === 'select'"
          v-model="draft[i]"
          :placeholder="field.placeholder ?? '请选择' + field.label"
          :options="options[i]"
        />
        <ElInput v-else v-model="draft[i]" :placeholder="field.placeholder ?? '请输入' + field.label" clearable />
      </ElFormItem>
    </ManagementFilters>
    <SectionCard :title="config.listTitle">
      <template #actions>
        <ElSpace wrap>
          <ImportExportDialog
            v-if="config.sheet && can('create') && can('update')"
            :sheet="config.sheet"
            :rows="filteredRows"
            :reload="reloadAfterImport"
          />
          <ElButton v-if="can('create')" type="primary" @click="open('create')">新建</ElButton>
        </ElSpace>
      </template>
      <ResizableTable
        :data="pagedRows"
        :row-key="(row: Row) => String(config.rowKey(row))"
        :empty-text="config.emptyText"
        stripe
      >
        <ElTableColumn
          v-for="column in config.columns"
          :key="column.header"
          :label="column.header"
          min-width="124"
          show-overflow-tooltip
        >
          <template #default="{ row }">{{ displayValue(column.getValue(row)) }}</template>
        </ElTableColumn>
        <ElTableColumn label="操作" :width="compact ? 84 : 164" :resizable="false" fixed="right">
          <template #default="{ row }">
            <ElDropdown v-if="compact" trigger="click">
              <ElButton link type="primary">更多</ElButton>
              <template #dropdown>
                <ElDropdownMenu>
                  <ElDropdownItem @click="open('detail', row)">详情</ElDropdownItem>
                  <ElDropdownItem v-if="can('update')" @click="open('edit', row)">编辑</ElDropdownItem>
                  <ElDropdownItem v-if="can('delete')" :disabled="!!config.deleteBlocked?.(row)" @click="remove(row)">
                    {{ config.deleteBlocked?.(row) || "删除" }}
                  </ElDropdownItem>
                </ElDropdownMenu>
              </template>
            </ElDropdown>
            <ElSpace v-else>
              <ElButton link type="primary" @click="open('detail', row)">详情</ElButton>
              <ElButton link type="primary" v-if="can('update')" @click="open('edit', row)">编辑</ElButton>
              <ElTooltip v-if="can('delete')"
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
      </ResizableTable>

      <ElRow v-if="filteredRows.length > pageSize" class="toolbar" justify="space-between" align="middle">
        <ElText>共 {{ filteredRows.length }} 条，每页 {{ pageSize }} 条</ElText>
        <ManagementPagination :page="currentPage" :page-size="pageSize" :total="filteredRows.length"
          always-show @change="currentPage = $event" />
      </ElRow>
    </SectionCard>
  </div>
  <component
    v-if="mode !== 'list'"
    :is="dialogMode ? ManagementDialog : SectionCard"
    :title="pageTitle"
    v-bind="dialogMode ? { modelValue: true, saving: submitting, width: 'min(540px, 92vw)' } : {}"
    @update:model-value="closeDialog"
  >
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
        :class="{ 'form-grid': !dialogMode }"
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
        <slot name="form-extra" :mode="mode" :row="selectedRow" :form="form" :update-form="updateForm" />
      </ElForm>
      <EntityFormActions
        v-if="!readonly && !dialogMode"
        :disabled="submitDisabled"
        :loading="submitting"
        :loading-text="mode === 'create' ? '提交中...' : '保存中...'"
        :on-submit="validateAndSubmit"
        :submit-text="mode === 'create' ? '提交' : '保存'"
      />
    </template>
    <template v-if="dialogMode" #footer>
      <template v-if="readonly || mode === 'history'">
        <ElButton @click="closeDialog">关闭</ElButton>
        <ElButton v-if="readonly" type="primary" @click="mode = 'history'">查看更新记录</ElButton>
        <ElButton v-else type="primary" @click="mode = 'detail'">返回详情</ElButton>
      </template>
      <template v-else>
        <ElButton :disabled="submitting" @click="closeDialog">取消</ElButton>
        <ElButton type="primary" :disabled="submitDisabled" :loading="submitting" @click="validateAndSubmit">
          {{ mode === "create" ? "提交" : "保存" }}
        </ElButton>
      </template>
    </template>
  </component>
</template>
<style scoped>
.delete-trigger {
  display: inline-flex;
}
</style>
