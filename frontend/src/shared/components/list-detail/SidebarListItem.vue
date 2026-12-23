<script setup lang="ts">
/**
 * 【文件说明】展示侧栏记录，提供默认改名和删除操作，允许业务页替换行尾操作。
 * 【上游调用】RequirementList.vue、DevelopmentWorkbenchPage.vue、DatabaseConnectionList.vue
 * 【模块依赖】Element Plus、confirmDelete
 * 【应用场景】展示记录名称、可选状态与详情，提供改名回调时支持重命名。
 */
import { ElMessageBox } from "element-plus";
import { Delete, Edit } from "@element-plus/icons-vue";
import { confirmDelete } from "@/shared/utils/confirmDelete";

const props = withDefaults(defineProps<{
  itemName: string;
  label: string;
  tooltip?: string;
  selected: boolean;
  disabled?: boolean;
  actionsDisabled?: boolean;
  readonly?: boolean;
  maxLength?: number;
  allowDelete?: boolean;
  deleteMessage?: string;
  saveName?: (name: string) => void | Promise<boolean>;
}>(), { readonly: false, allowDelete: true, maxLength: 128, deleteMessage: "" });
const promptOpen = defineModel<boolean>("promptOpen", { default: false });
const emit = defineEmits<{ select: []; remove: [] }>();

async function rename() {
  promptOpen.value = true;
  const { itemName, label, maxLength } = props;
  try {
    await ElMessageBox.prompt(`请输入新的${itemName}名称`, `修改${itemName}名称`, {
      inputValue: label,
      confirmButtonText: "保存",
      cancelButtonText: "取消",
      inputValidator: value => !!value?.trim() && Array.from(value.trim()).length <= maxLength
        || `请输入${itemName}名称，最多 ${maxLength} 字`,
      async beforeClose(action, state, done) {
        if (state.confirmButtonLoading) return;
        if (action !== "confirm") return done();
        const name = state.inputValue.trim();
        if (name === label) return done();
        state.confirmButtonLoading = true;
        try {
          if (await props.saveName?.(name) !== false) return done();
          state.validateError = true;
          state.editorErrorMessage = "保存失败，请重试";
        } finally {
          state.confirmButtonLoading = false;
        }
      },
    });
  } catch {
    // 取消或关闭弹窗时保留原名。
  } finally {
    promptOpen.value = false;
  }
}

async function remove() {
  promptOpen.value = true;
  try {
    if (!await confirmDelete(props.deleteMessage)) return;
  } finally {
    promptOpen.value = false;
  }
  emit("remove");
}
</script>

<template>
  <div class="sidebar-row" :class="{ selected }">
    <ElButton
      text class="row-name" :class="{ 'with-details': $slots.details }" :disabled="disabled" :aria-current="selected ? 'true' : undefined"
      :title="tooltip || label" @click="emit('select')"
    >
      <span v-if="$slots.prefix" class="row-prefix"><slot name="prefix" /></span>
      <span v-if="$slots.details" class="row-details">
        <strong class="row-label">{{ label }}</strong>
        <slot name="details" />
      </span>
      <span v-else class="row-label">{{ label }}</span>
    </ElButton>
    <slot v-if="!readonly" name="actions">
      <ElButton
        v-if="saveName" text :icon="Edit" :disabled="disabled || actionsDisabled"
        :aria-label="`修改${itemName}名称：${label}`" :title="`修改${itemName}名称`" @click="rename"
      />
      <ElButton
        v-if="allowDelete" text type="danger" :icon="Delete" :disabled="disabled || actionsDisabled"
        :aria-label="`删除${itemName}：${label}`" :title="`删除${itemName}`" @click="remove"
      />
    </slot>
  </div>
</template>

<style scoped>
.sidebar-row {
  box-sizing: border-box;
  background: var(--el-fill-color-light);
  border: 1px solid transparent;
  padding: 1px 6px;
  border-radius: 8px;
  display: flex;
  align-items: center;
  gap: 4px;
  margin-bottom: 5px;
}
.sidebar-row :deep(> .el-button) { margin: 0; padding: 0 6px; }
.sidebar-row :deep(> .el-button:not(.row-name)) { flex: 0 0 26px; }
.sidebar-row:hover { background: var(--el-color-primary-light-9); border-color: var(--el-color-primary-light-7); }
.sidebar-row.selected { background: var(--el-color-primary-light-8); border-color: var(--el-color-primary-light-5); }
.row-name {
  --el-fill-color-light: transparent;
  --el-fill-color: transparent;
  flex: 1;
  min-width: 0;
}
.row-name :deep(> span) { min-width: 0; width: 100%; justify-content: center; }
.row-name.with-details { height: auto; }
.row-details { display: grid; grid-template-columns: minmax(0, 1fr); gap: 4px; width: 100%; padding: 9px 0; text-align: left; }
.row-details .row-label { text-align: left; font-size: var(--el-font-size-base); }
.row-prefix { display: inline-flex; justify-content: center; flex: 0 0 16px; margin-right: 4px; }
.row-label {
  flex: 1;
  min-width: 0;
  text-align: center;
  font-size: var(--el-font-size-extra-small);
  line-height: 22px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
