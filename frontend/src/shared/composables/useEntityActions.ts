import { ElMessage } from "element-plus";

export function useEntityActions<Create extends unknown[], Update extends unknown[], Id>(
  label: string,
  refresh: () => Promise<void>,
  api: {
    create: (...args: Create) => Promise<unknown>;
    update: (...args: Update) => Promise<unknown>;
    remove: (id: Id) => Promise<void>;
  },
) {
  async function save(action: () => Promise<unknown>, verb: string) {
    try {
      await action();
      await refresh();
      ElMessage.success(`${label}已${verb}`);
      return true;
    } catch (error) {
      ElMessage.error(error instanceof Error ? error.message : `${label}${verb}失败`);
      return false;
    }
  }
  return {
    create: (...args: Create) => save(() => api.create(...args), "新建"),
    update: (...args: Update) => save(() => api.update(...args), "更新"),
    remove: (id: Id) => save(() => api.remove(id), "删除"),
  };
}
