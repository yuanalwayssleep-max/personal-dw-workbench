/**
 * 【页面名称】模型管理
 * 【页面路径】模型开发->模型管理
 * 【页面业务场景描述】批量导入模型清单时，用表名匹配已有模型的英文名，区分新增和更新。
 */
import { models } from "@/modules/modeling/api/modeling";
import type { WarehouseModel } from "@/modules/modeling/types";
import type { SheetConfig } from "@/shared/types/importExport";
import type { useProjectScope } from "@/app/composables/useProjectScope";

export function modelSheet(workspace: Pick<ReturnType<typeof useProjectScope>, "activeCompanyName" | "activeProject">, rows: () => WarehouseModel[]): SheetConfig<WarehouseModel> {
  return {
    name: "模型管理",
    api: models,
    description: "支持导入 XLSX 或 CSV 文件，使用模型表名作为模型英文名匹配新增或更新。",
    headers: ["模型中文名", "模型库名", "模型表名", "模型业务域", "模型数据域", "模型分层", "数据库类型"],
    example: ["订单明细模型", "dw_trade", "dwd_trade_order_detail_di", "交易", "DWD", "明细表", "Hive"],
    previewIndexes: [0, 1, 2, 4],
    cells: (r) => [
      r.model_name,
      r.model_database_name || "-",
      r.model_table_name || r.table_name,
      r.model_business_domain,
      r.model_data_domain,
      r.model_layer,
      r.storage_type,
    ],
    parser(headers) {
      // 按表头名称确定列位置，允许用户调整列顺序。
      const indexes = this.headers.map((h) => headers.indexOf(h));
      if (indexes.includes(-1)) throw new Error("模型导入表缺少必要列，请核对模板字段。");
      const company = workspace.activeCompanyName;
      const project = workspace.activeProject;
      if (!company || !project) throw new Error("请先在顶部选择当前公司和项目，再执行模型导入。");
      // 按模型英文名在全部模型中匹配，导入表中的模型表名用作英文名。
      const index = new Map(rows().map((m) => [m.model_code, m]));
      return (cells, rowNo) => {
        const [name, db, table, business, domain, layer, storage] = indexes.map((i) => cells[i] ?? "");
        const label = name || table;
        if (!name || !db || !table) return { label, reason: "模型中文名、模型库名、模型表名不能为空" };
        if (!business || !domain || !layer || !storage)
          return { label, reason: "模型业务域、模型数据域、模型分层、数据库类型不能为空" };
        const old = index.get(table);
        const now = new Date().toISOString();
        return {
          label,
          existingId: old?.id,
          payload: {
            id: old?.id ?? Date.now() + rowNo,
            // 新增和更新都使用解析文件时选中的公司和项目，更新会替换原项目关联。
            company_name: company,
            project_ids: [project.id],
            project_names: [project.name],
            model_code: table,
            model_name: name,
            model_database_name: db,
            model_table_name: table,
            model_business_domain: business,
            model_data_domain: domain,
            model_layer: layer,
            layer: domain,
            subject_domain: business,
            model_type: layer,
            storage_type: storage,
            table_name: db + "." + table,
            table_description: old?.table_description ?? name + "导入生成",
            partition_field: old?.partition_field ?? "dt",
            owner: old?.owner ?? "当前用户",
            status: old?.status ?? "草稿",
            tags: old?.tags ?? [],
            schedule_cycle: old?.schedule_cycle ?? "天",
            refresh_mode: old?.refresh_mode ?? "增量",
            core_metric: old?.core_metric ?? null,
            remark: old?.remark ?? null,
            created_at: old?.created_at ?? now,
            updated_at: now,
          },
        };
      };
    },
  };
}
