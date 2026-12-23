/**
 * 【文件说明】复用表格下载、解析、预览和批量写入流程。
 * 【上游调用】ImportExportDialog.vue
 * 【模块依赖】types/importExport、utils/importSheet、utils/simpleXlsx
 * 【应用场景】导入模型和知识库数据，汇总逐行错误并在批次结束后刷新。
 */
import { computed, ref, shallowRef } from "vue";
import { ElMessage } from "element-plus";
import type { SheetConfig } from "@/shared/types/importExport";
import { parseImportFile } from "@/shared/utils/importSheet";
import { downloadXlsx } from "@/shared/utils/simpleXlsx";

type Pending<T> = { rowNo: number; label: string; payload: T; existingId?: number };
type Issue = { rowNo: number; label: string; reason: string };

export function useSheetTransfer<T>(sheet: SheetConfig<T>, reload: () => Promise<void>) {
  const visible = ref(false);
  const busy = ref<"download" | "parse" | "save" | null>(null);
  const fileName = ref("");
  const error = ref("");
  const result = ref("");
  const invalidRows = shallowRef<Issue[]>([]);
  const writeErrors = shallowRef<Issue[]>([]);
  const issues = computed(() => [...invalidRows.value, ...writeErrors.value]);
  const pending = shallowRef<Pending<T>[]>([]);
  const updates = computed(() => pending.value.filter((row) => row.existingId != null).length);
  const preview = computed(() =>
    pending.value.slice(0, 6).map((row) => ({
      rowNo: row.rowNo,
      cells: sheet.cells(row.payload),
      action: row.existingId == null ? "新增" : "更新",
    })),
  );

  function clear() {
    fileName.value = error.value = result.value = "";
    invalidRows.value = [];
    writeErrors.value = [];
    pending.value = [];
  }

  async function download(rows?: string[][]) {
    if (busy.value) return;
    busy.value = "download";
    try {
      await downloadXlsx(sheet.name + (rows ? "列表.xlsx" : "导入模板.xlsx"), [
        sheet.headers,
        ...(rows ?? [sheet.example]),
      ]);
    } catch (e) {
      ElMessage.error(e instanceof Error ? e.message : "下载失败，请稍后重试。");
    } finally {
      busy.value = null;
    }
  }

  async function prepare(file: File) {
    if (busy.value) return;
    busy.value = "parse";
    clear();
    try {
      const [header, ...rows] = await parseImportFile(file);
      if (!rows.length) throw new Error("导入文件为空，请先填写模板数据。");
      const parse = sheet.parser(header.map((cell) => cell.trim()));
      const valid: Pending<T>[] = [];
      const invalid: Issue[] = [];
      rows.forEach((row, i) => {
        const rowNo = i + 2;
        const cells = row.map((cell) => cell.trim());
        if (!cells.some(Boolean)) return;
        while (cells.length < sheet.headers.length) cells.push("");
        const parsed = parse(cells, rowNo);
        if ("reason" in parsed) invalid.push({ rowNo, ...parsed });
        else valid.push({ rowNo, ...parsed });
      });
      if (!valid.length && !invalid.length) throw new Error("未识别到可导入的数据行。");
      fileName.value = file.name;
      pending.value = valid;
      invalidRows.value = invalid;
    } catch (e) {
      error.value = e instanceof Error ? e.message : "导入失败，请检查文件格式。";
    } finally {
      busy.value = null;
    }
  }

  async function confirm() {
    if (busy.value || !pending.value.length) return;
    busy.value = "save";
    error.value = "";
    let created = 0,
      updated = 0;
    const failures: Issue[] = [];
    const retry: Pending<T>[] = [];
    const isRetry = writeErrors.value.length > 0;
    try {
      for (const row of pending.value) {
        const { rowNo, label, payload, existingId } = row;
        try {
          if (existingId != null) {
            await sheet.api.update(existingId, payload);
            updated++;
          } else {
            await sheet.api.create(payload);
            created++;
          }
        } catch (e) {
          retry.push(row);
          failures.push({ rowNo, label, reason: e instanceof Error ? e.message : "接口保存失败" });
        }
      }
      // 仅重试接口报错的行。格式不合格的行仍需修改文件后重新导入。
      writeErrors.value = failures;
      pending.value = retry;
      if (!retry.length) fileName.value = "";
      result.value = isRetry
        ? `重试完成，本次新增 ${created} 条，更新 ${updated} 条，仍有 ${issues.value.length} 条未导入。`
        : `导入完成，新增 ${created} 条，更新 ${updated} 条，失败 ${issues.value.length} 条。`;
      if (created + updated > 0) await reload();
    } catch (e) {
      error.value = e instanceof Error ? e.message : "刷新数据失败";
    } finally {
      busy.value = null;
    }
  }

  return {
    visible,
    busy,
    fileName,
    error,
    result,
    issues,
    pending,
    updates,
    preview,
    clear,
    download,
    prepare,
    confirm,
  };
}
