<script setup lang="ts" generic="Form extends object">
/**
 * 【文件说明】按字段配置渲染编辑控件和只读内容。
 * 【上游调用】EntityManagementPage.vue
 * 【模块依赖】Element Plus、types/management
 * 【应用场景】统一处理下拉联动、多选、只读链接及密码脱敏。
 */
import type { FormItemRule } from "element-plus";
import type { FormField } from "@/shared/types/management";

const props = defineProps<{ fields: FormField<Form>[]; readonly: boolean; editing: boolean; submitting: boolean }>();
const form = defineModel<Form>({ required: true });

function disabled(field: FormField<Form>) {
  return props.readonly || props.submitting || (props.editing && !!field.lockOnEdit);
}

function rules(field: FormField<Form>): FormItemRule[] {
  if (!field.required) return [];
  if (field.type === "checkbox") {
    return [{ type: "array", required: true, min: 1, message: field.requiredMessage || "请选择" + field.label }];
  }
  return [{ required: true, whitespace: true, message: field.label + "不能为空" }];
}

function change(field: FormField<Form>, value: string | (string | number | boolean)[]) {
  if (field.type === "display" || disabled(field)) return;
  // 将字段和联动结果一起提交给父组件，避免公司变更后短暂保留旧项目。
  const next = { ...form.value, [field.key]: value };
  if (field.type === "select") field.onChange?.(next);
  form.value = next;
}
function checked(value: unknown) {
  return Array.isArray(value) ? value : [];
}
function text(value: unknown) {
  return String(value ?? "");
}
</script>
<template>
  <template v-for="field in fields" :key="field.type === 'display' ? field.label : field.key">
    <ElFormItem v-if="field.type === 'display'" :label="field.label" class="full-width">
      <ElText>{{ field.value(form, readonly) }}</ElText>
    </ElFormItem>
    <ElFormItem
      v-else
      :label="field.label"
      :prop="field.key"
      :class="{ 'full-width': field.fullWidth || field.type === 'textarea' || field.type === 'checkbox' }"
      :rules="rules(field)"
    >
      <template v-if="field.type === 'checkbox'">
        <ElText v-if="readonly && field.detail" class="multiline">{{ field.detail(form) }}</ElText>
        <ElCheckboxGroup
          v-else-if="field.options(form).length"
          :disabled="disabled(field)"
          :model-value="checked(form[field.key])"
          @update:model-value="change(field, $event)"
        >
          <ElCheckbox v-for="option in field.options(form)" :key="option.value" :value="option.value">
            {{ option.label }}
          </ElCheckbox>
        </ElCheckboxGroup>
        <ElText v-else type="info">{{ field.emptyText(form) }}</ElText>
      </template>
      <ElSelect
        v-else-if="field.type === 'select'"
        :disabled="disabled(field)"
        :model-value="text(form[field.key])"
        :empty-values="[null, undefined]"
        :clearable="field.clearable"
        :filterable="field.filterable"
        @update:model-value="change(field, $event ?? '')"
      >
        <ElOption v-if="field.emptyLabel" :label="field.emptyLabel" value="" />
        <ElOption
          v-for="item in field.options"
          :key="typeof item === 'string' ? item : item.value"
          :label="typeof item === 'string' ? item : item.label"
          :value="typeof item === 'string' ? item : item.value"
        />
      </ElSelect>
      <ElText v-else-if="readonly && field.type === 'password'">{{ form[field.key] ? "********" : "-" }}</ElText>
      <template v-else-if="readonly && field.type === 'link'">
        <ElLink v-if="form[field.key]" type="primary" :href="text(form[field.key])" rel="noreferrer" target="_blank">
          {{ form[field.key] }}
        </ElLink>
        <ElText v-else>-</ElText>
      </template>
      <ElText v-else-if="readonly && field.type === 'textarea'" class="multiline">{{ form[field.key] || "-" }}</ElText>
      <ElInput
        v-else
        :model-value="text(form[field.key])"
        :type="field.type === 'link' ? 'text' : field.type"
        :rows="4"
        :show-password="field.type === 'password'"
        :disabled="disabled(field)"
        :placeholder="field.placeholder ?? (field.required ? '请输入' + field.label : '选填')"
        @update:model-value="change(field, $event)"
      />
    </ElFormItem>
  </template>
</template>
