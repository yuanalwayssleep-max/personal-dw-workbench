<script setup lang="ts" generic="Row extends object, Id extends string | number, Form extends object, Payload">
/**
 * 【文件说明】从字段定义生成表单、查询条件、表头和校验规则。
 * 【上游调用】项目管理、系统设置、知识库和模型管理页面
 * 【模块依赖】EntityManagementPage、types/entitySchema、types/management
 * 【应用场景】新增管理页面时复用字段定义，按业务需要定制取值和提交参数。
 */
import type { EntitySchema, SchemaControl } from "@/shared/types/entitySchema";
import type { FormField, ManagementConfig } from "@/shared/types/management";
import EntityManagementPage from "./EntityManagementPage.vue";

const { page, createDisabled, dialogMode } = defineProps<{
  page: EntitySchema<Row, Id, Form, Payload>;
  createDisabled?: boolean;
  dialogMode?: boolean;
}>();
type Key = Extract<keyof Form, string>;
const keys = Object.keys(page.fields) as Key[];

function visibleField(key: Key): SchemaControl<Form> {
  const field = page.fields[key];
  if ("hidden" in field) throw new Error("隐藏字段不可用于展示：" + key);
  return field;
}

// 表单和接口通常同名。关联字段或结构不同的字段通过 read 转换。
function read(row: Row, key: Key): unknown {
  const field = page.fields[key];
  return field.read ? field.read(row) : Reflect.get(row, key);
}
function display(row: Row, key: Key) {
  return page.fields[key].display?.(row) ?? String(read(row, key) ?? "");
}

function createForm(row: Row | null): Form {
  const entries = keys.map((key) => {
    const field = page.fields[key];
    const value = (row ? read(row, key) : undefined) ?? field.initial;
    if (Array.isArray(value)) return [key, [...value]];
    if ("hidden" in field) return [key, value];
    return [key, value ?? (field.type === "checkbox" ? [] : "")];
  });
  return Object.fromEntries(entries) as Form;
}

function buildFields() {
  const fields: FormField<Form>[] = [];
  for (const key of keys) {
    if ("hidden" in page.fields[key]) continue;
    const field = visibleField(key);
    // 保留选项的动态读取，避免组件初始化时工作台数据尚未加载。
    const control =
      field.type !== "checkbox" && "options" in field
        ? {
            ...field,
            key,
            type: "select",
            get options() {
              return field.options;
            },
          }
        : { ...field, key };
    fields.push(control as FormField<Form>);
  }
  return fields;
}

const config: ManagementConfig<Row, Id, Form, Payload> = {
  ...page,
  emptyText: page.emptyText ?? "未查询到匹配的" + (page.actionLabel ?? page.name) + "。",
  sheet: page.sheet?.(page.rows),
  columns: page.columns.map((key) =>
    typeof key === "string" ? { header: visibleField(key).label, getValue: (row) => display(row, key) } : key,
  ),
  filters: page.filters.map((key) => {
    if (typeof key !== "string") return key;
    const field = visibleField(key);
    const select = "options" in field;
    return {
      label: field.label,
      type: select ? "select" : undefined,
      value: (row) => display(row, key),
    };
  }),
  fields: buildFields(),
  form: createForm,
  validate(form, id) {
    for (const rule of page.unique ?? []) {
      const duplicate = page
        .rows()
        .some(
          (row) =>
            page.rowKey(row) !== id &&
            rule.keys.every((key) => String(read(row, key) ?? "") === String(form[key] ?? "").trim()),
        );
      if (duplicate) return rule.message;
    }
    return page.validate?.(form, id) ?? null;
  },
  payload(form, row) {
    // 只处理已声明的可编辑文本，隐藏字段保留接口原值。
    const values = { ...form };
    for (const key of keys) {
      const value = form[key];
      if (typeof value !== "string" || "hidden" in page.fields[key]) continue;
      const trimmed = value.trim();
      Object.assign(values, { [key]: page.emptyAsNull && !trimmed ? null : trimmed });
    }
    return page.payload(values, row);
  },
  deleteMessage:
    page.deleteMessage ??
    ((row) => "确认删除" + (page.actionLabel ?? page.name) + "“" + display(row, page.titleKey) + "”吗？"),
};
</script>
<template>
  <EntityManagementPage :config="config" :create-disabled="createDisabled" :dialog-mode="dialogMode">
    <template #list-summary><slot name="list-summary" /></template>
    <template #form-extra="scope"><slot name="form-extra" v-bind="scope" /></template>
  </EntityManagementPage>
</template>
