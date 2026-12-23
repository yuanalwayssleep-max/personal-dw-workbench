/**
 * 【文件说明】定义表格模板、逐行解析结果和写入接口。
 * 【上游调用】模型和知识库的导入规则、useSheetTransfer、ImportExportDialog
 * 【模块依赖】TypeScript 泛型
 * 【应用场景】统一预览、校验和写入时的数据结构。
 */

export type ParsedRow<T> = { label: string; payload: T; existingId?: number } | { label: string; reason: string };

export interface SheetConfig<T> {
  name: string;
  description: string;
  headers: string[];
  example: string[];
  previewIndexes: number[];
  cells: (item: T) => string[];
  // 每个文件单独构造解析器，避免文件间共享去重状态。
  parser: (headers: string[]) => (cells: string[], rowNo: number) => ParsedRow<T>;
  api: {
    create: (item: T) => Promise<unknown>;
    update: (id: number, item: T) => Promise<unknown>;
  };
}
