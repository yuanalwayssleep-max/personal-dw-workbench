/**
 * 【文件说明】统一表单校验、提交锁和成功关闭行为。
 * 【上游调用】提示词和仓库编辑弹窗
 * 【模块依赖】Vue、Element Plus 表单实例
 * 【应用场景】提交前清除旧字段提示，校验或保存失败时保留输入。
 */
import { nextTick, onScopeDispose, ref } from "vue";
import type { FormInstance } from "element-plus";

export function useDialogForm(options: {
  prepare: () => void;
  save: () => Promise<unknown>;
  saved: () => void;
  failed: (cause: unknown) => void;
  blocked?: () => boolean;
}) {
  const visible = ref(true);
  const saving = ref(false);
  const form = ref<FormInstance>();
  let disposed = false;
  onScopeDispose(() => { disposed = true; });

  async function submit() {
    if (disposed || !visible.value || saving.value || !form.value || options.blocked?.()) return;
    saving.value = true;
    try {
      options.prepare();
      await nextTick();
      if (disposed || !await form.value?.validate().catch(() => false)) return;
      if (disposed || !visible.value || options.blocked?.()) return;
      await options.save();
    } catch (cause) {
      if (!disposed) options.failed(cause);
      return;
    } finally {
      saving.value = false;
    }
    if (!disposed) {
      visible.value = false;
      options.saved();
    }
  }
  return { visible, saving, form, submit };
}
