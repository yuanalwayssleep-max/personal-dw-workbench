import { ElMessage } from "element-plus";
import { useWorkspaceStore } from "@/stores/workspace";

export function useEntityActions<Create extends unknown[], Update extends unknown[], Id>(
  label: string,
  api: {
    create: (...args: Create) => Promise<unknown>;
    update: (...args: Update) => Promise<unknown>;
    remove: (id: Id) => Promise<void>;
  },
) {
  const workspace = useWorkspaceStore();
  async function save(action: () => Promise<unknown>, verb: string) {
    workspace.error = null;
    try {
      await action();
      await workspace.loadAll();
      ElMessage.success(`${label}已${verb}`);
      return true;
    } catch (error) {
      workspace.error = error instanceof Error ? error.message : `${label}${verb}失败`;
      return false;
    }
  }
  return {
    create: (...args: Create) => save(() => api.create(...args), "新建"),
    update: (...args: Update) => save(() => api.update(...args), "更新"),
    remove: (id: Id) => save(() => api.remove(id), "删除"),
  };
}
