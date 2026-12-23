/**
 * 【页面名称】规范标准、业务口径、指标体系
 * 【页面路径】知识库->规范标准、知识库->业务口径、知识库->指标体系
 * 【页面业务场景描述】维护知识条目时统一处理通用范围、关联项目和记录时间。
 */
import { useCompanyFields } from "@/app/composables/useCompanyFields";
import type { BusinessGlossary, KnowledgeStandard, MetricDefinition } from "@/modules/knowledge/types";
import type { EntitySchema } from "@/shared/types/entitySchema";

type KnowledgeRow = BusinessGlossary | KnowledgeStandard | MetricDefinition;
export type KnowledgeConfig<Row extends KnowledgeRow> = EntitySchema<Row, number, Row>;

export function useKnowledgeConfig(name: string) {
  const { companyField, projectField } = useCompanyFields("适用项目", "未选择公司时默认为通用" + name + "。", {
    general: true,
  });
  const hidden = { hidden: true } as const;
  return {
    company: {
      ...companyField,
      get options() {
        return companyField.options;
      },
      display: (row: KnowledgeRow) => row.company_name ?? "通用",
    },
    projects: { ...projectField, display: (row: KnowledgeRow) => row.project_names.join("、") || "全部项目" },
    metadata: {
      id: { ...hidden, initial: 0 },
      created_at: { ...hidden, initial: "" },
      updated_at: { ...hidden, initial: "" },
      project_names: { ...hidden, initial: [] },
    },
    defaults: {
      name,
      emptyAsNull: true,
      rowKey: (row: KnowledgeRow) => row.id,
      updatedAt: (row: KnowledgeRow) => row.updated_at,
      validate(form: KnowledgeRow) {
        return !form.company_name?.trim() && form.project_ids.length ? "选择项目时必须先选择所属公司" : null;
      },
      payload<Row extends KnowledgeRow>(form: Row, row: Row | null): Row {
        const now = new Date().toISOString();
        return { ...form, id: row?.id ?? Date.now(), created_at: row?.created_at ?? now, updated_at: now };
      },
    },
  };
}
