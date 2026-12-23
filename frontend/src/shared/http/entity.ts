/**
 * 【文件说明】为同类资源生成增删改查和历史查询方法。
 * 【上游调用】settings.ts、knowledge.ts、modeling.ts
 * 【模块依赖】client.ts、@/types/api
 * 【应用场景】管理页接入遵循相同路径规则的资源。
 */

import type { EntityHistoryEntry } from "@/shared/types/api";
import { apiDelete, apiPost, apiPut, getItems } from "./client";

/**
 * 为同一资源生成列表、新建、更新、删除和更新记录查询方法。
 * Row 表示单条记录，Id 默认为数字。使用名称或字符串编号时传入 string。
 * @param path 资源集合的路径，例如 /projects，不含 /api/v1 前缀和末尾斜杠。
 */
export function entityApi<Row, Id extends string | number = number>(path: string) {
  // 只编码标识符，避免名称中的问号、井号等字符改变 URL 的含义。
  const itemPath = (id: Id) => `${path}/${encodeURIComponent(id)}`;
  return {
    list: (signal?: AbortSignal) => getItems<Row>(path, signal),
    create: (row: Row) => apiPost<Row, Row>(path, row),
    update: (id: Id, row: Row) => apiPut<Row, Row>(itemPath(id), row),
    remove: (id: Id) => apiDelete(itemPath(id)),
    /** 查询指定记录的变更历史，每一项都是独立的历史条目。 */
    history: (id: Id) => getItems<EntityHistoryEntry>(`${itemPath(id)}/history`),
  };
}
