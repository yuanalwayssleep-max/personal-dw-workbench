/**
 * 【文件说明】管理数仓模型和后端 SQL 资产。
 * 【上游调用】ModelManagementPage.vue、useSqlLibrary.ts、modelImportExport.ts
 * 【模块依赖】entity.ts、client.ts、@/types/api
 * 【应用场景】更新模型字段、查看、编辑和收藏常用 SQL。
 */

import type { SqlAsset, WarehouseModel } from "@/modules/modeling/types";
import { apiGet, apiPost, apiPut, getItems } from "@/shared/http/client";
import { entityApi } from "@/shared/http/entity";

/** 模型更新时通过 URL 指定模型，通过 project_ids 维护项目关联。 */
type ModelUpdate = Omit<WarehouseModel, "id" | "project_names" | "created_at" | "updated_at">;

export const models = {
  ...entityApi<WarehouseModel>("/warehouse-models"),
  update(id: number, row: WarehouseModel) {
    // Omit 只约束编译期类型，实际发送前还要从对象中移除这些字段。
    const { id: _id, project_names, created_at, updated_at, ...body } = row;
    return apiPut<WarehouseModel, ModelUpdate>(`/warehouse-models/${id}`, body);
  },
};

const sqlWriteTimeout = 30_000;
export type SqlInput = Pick<SqlAsset, "environment_id" | "title" | "sql_type" | "content" | "dialect" | "summary" | "tags">;

type SqlUpdate = Omit<SqlInput, "environment_id"> &
  Pick<SqlAsset, "is_favorite" | "status"> & { expected_updated_at: string };

/** 读写后端保存的常用 SQL。 */
export const sqlAssets = {
  list: (signal?: AbortSignal) => getItems<SqlAsset>("/sql-assets", signal),
  get: (id: number) => apiGet<SqlAsset>(`/sql-assets/${id}`),
  update: (id: number, body: SqlUpdate) => apiPut<SqlAsset, SqlUpdate>(`/sql-assets/${id}`, body, sqlWriteTimeout),
  favorite: (id: number, value: boolean) =>
    apiPost<SqlAsset, { is_favorite: boolean }>(`/sql-assets/${id}/favorite`, { is_favorite: value }, sqlWriteTimeout),
  create: (body: SqlInput) => apiPost<SqlAsset, SqlInput>("/sql-assets", body, sqlWriteTimeout),
};
