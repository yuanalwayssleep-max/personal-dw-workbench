/**
 * 【文件说明】统一管理页面模式、表单草稿、增删改和导入刷新。
 * 【上游调用】EntityManagementPage.vue
 * 【模块依赖】useEntityActions、stores/workspace、types/management、confirmDelete
 * 【应用场景】按记录标识回显和校验数据，提交成功后返回列表。
 */
import { computed, ref, shallowRef, watch } from "vue";
import type { ManagementConfig, ManagementMode } from "@/types/management";
import { useWorkspaceStore } from "@/stores/workspace";
import { confirmDelete } from "@/utils/confirmDelete";
import { useEntityActions } from "./useEntityActions";

export function useEntityForm<Row extends object, Id extends string | number, Form extends object, Payload>(
  config: ManagementConfig<Row, Id, Form, Payload>,
  resetSearch: () => void,
) {
  const workspace = useWorkspaceStore();
  const actions = useEntityActions(config.actionLabel ?? config.name, config.api);
  const mode = ref<ManagementMode>("list");
  const selectedId = shallowRef<Id | null>(null);
  const selectedRow = computed(() =>
    selectedId.value === null ? null : (config.rows().find((row) => config.rowKey(row) === selectedId.value) ?? null),
  );
  const form = shallowRef<Form>(config.form(null));
  const error = ref<string | null>(null);
  const submitting = ref(false);
  watch(
    form,
    () => {
      error.value = null;
    },
    { flush: "sync" },
  );

  function open(next: "list" | "create" | "edit" | "detail", row: Row | null = null) {
    if (submitting.value) return;
    selectedId.value = row ? config.rowKey(row) : null;
    form.value = config.form(row);
    mode.value = next;
    if (next === "list") resetSearch();
  }

  async function submit() {
    if (submitting.value || (mode.value !== "create" && mode.value !== "edit")) return;
    const row = selectedRow.value;
    if (mode.value === "edit" && !row) {
      error.value = "当前记录已不存在，请返回列表。";
      return;
    }
    error.value = config.validate?.(form.value, selectedId.value) ?? null;
    if (error.value) return;
    const body = config.payload(form.value, row);
    submitting.value = true;
    let saved = false;
    try {
      saved = row ? await actions.update(config.rowKey(row), body) : await actions.create(body);
    } finally {
      submitting.value = false;
    }
    if (saved) open("list");
  }

  async function remove(row: Row) {
    if (config.deleteBlocked?.(row)) return;
    if (await confirmDelete(config.deleteMessage(row))) await actions.remove(config.rowKey(row));
  }

  async function reloadAfterImport() {
    await workspace.loadAll();
    resetSearch();
  }

  return { form, mode, selectedRow, selectedId, error, submitting, open, submit, remove, reloadAfterImport };
}
