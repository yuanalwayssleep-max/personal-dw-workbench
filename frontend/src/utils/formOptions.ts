/**
 * 【文件说明】生成去重、排序后的下拉选项。
 * 【上游调用】系统设置、知识库和模型管理页面
 * 【模块依赖】JavaScript Set、localeCompare
 * 【应用场景】根据列表数据生成中文筛选项，忽略空值。
 */
export function uniqueOptions(values: string[]) {
  return [...new Set(values.filter(Boolean))].sort((a, b) => a.localeCompare(b, "zh-CN"));
}
