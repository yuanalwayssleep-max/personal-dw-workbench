import { ElMessageBox } from "element-plus";

export async function confirmDelete(message: string) {
  try {
    await ElMessageBox.confirm(message, "删除确认", {
      type: "warning",
      confirmButtonText: "删除",
      confirmButtonClass: "el-button--danger",
      cancelButtonText: "取消",
    });
    return true;
  } catch {
    return false;
  }
}
