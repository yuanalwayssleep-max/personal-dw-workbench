/**
 * 【页面名称】规范标准、业务口径、指标体系
 * 【页面路径】知识库->规范标准、知识库->业务口径、知识库->指标体系
 * 【页面业务场景描述】批量维护规范、口径或指标时，核对导入清单中需要新增和更新的记录。
 */
import { glossaries, standards, metrics } from "@/modules/knowledge/api/knowledge";
import type { KnowledgeStandard, BusinessGlossary, MetricDefinition } from "@/modules/knowledge/types";
import type { SheetConfig } from "@/shared/types/importExport";

function checkHeaders(actual: string[], expected: string[]) {
  if (actual.length !== expected.length || expected.some((title, i) => actual[i] !== title)) {
    throw new Error("导入模板表头不匹配，请先下载最新模板。");
  }
}

// 新模板按所属公司定位，旧模板只有唯一匹配时才能更新已有记录。
function scopeLookup<T extends { company_name?: string | null }>(
  rows: T[],
  keyOf: (row: T) => string,
  withCompany: boolean,
) {
  const index = new Map<string, T | null>();
  const key = (name: string, company?: string | null) => JSON.stringify([name, withCompany ? company || null : null]);
  for (const row of rows) {
    const id = key(keyOf(row), row.company_name);
    index.set(id, index.has(id) ? null : row);
  }
  return (name: string, company?: string) => {
    const id = key(name, company);
    const old = index.get(id);
    return { id, old, owner: withCompany ? company || null : old?.company_name ?? null };
  };
}

const ambiguous = "多个公司有同名或同编码记录，请使用含所属公司列的新模板。";

function metadata(existing: KnowledgeStandard | BusinessGlossary | MetricDefinition | undefined, rowNo: number) {
  const now = new Date().toISOString();
  return {
    id: existing?.id ?? Date.now() + rowNo,
    company_name: existing?.company_name ?? null,
    project_ids: existing?.project_ids ?? [],
    project_names: existing?.project_names ?? [],
    created_at: existing?.created_at ?? now,
    updated_at: now,
  };
}

export function glossarySheet(records: () => BusinessGlossary[]): SheetConfig<BusinessGlossary> {
  return {
    name: "业务口径",
    api: glossaries,
    description: "支持导入 XLSX 或 CSV 文件，按所属公司和口径名称匹配，所属公司留空表示通用。",
    headers: ["口径名称", "业务域", "口径定义", "统计范围", "数据来源", "备注", "所属公司"],
    example: [
      "支付用户",
      "交易",
      "统计周期内至少发生一次有效支付的去重用户",
      "仅包含有效支付订单，按自然日统计",
      "交易事实表 / 支付流水表",
      "用于交易经营分析",
      "",
    ],
    previewIndexes: [0, 1, 2],
    cells: (r) => [
      r.glossary_name,
      r.business_domain,
      r.definition,
      r.statistical_scope ?? "",
      r.data_source ?? "",
      r.note ?? "",
      r.company_name ?? "",
    ],
    parser(headers) {
      const scoped = headers.length === this.headers.length;
      checkHeaders(headers, scoped ? this.headers : this.headers.slice(0, -1));
      const lookup = scopeLookup(records(), (r) => r.glossary_name, scoped);
      const seen = new Set<string>();
      return ([label, domain, definition, scope, source, note, company], rowNo) => {
        const { id, old, owner } = lookup(label, company);
        if (old === null) return { label, reason: ambiguous };
        if (!label || !definition) return { label, reason: "必填字段为空" };
        if (!old && seen.has(id)) return { label, reason: `导入文件内口径名称重复：${label}` };
        seen.add(id);
        return {
          label,
          existingId: old?.id,
          payload: {
            ...metadata(old, rowNo),
            company_name: owner,
            glossary_name: label,
            business_domain: domain || "其他",
            definition,
            statistical_scope: scope || null,
            data_source: source || null,
            note: note || null,
          },
        };
      };
    },
  };
}

export function standardSheet(records: () => KnowledgeStandard[]): SheetConfig<KnowledgeStandard> {
  return {
    name: "规范标准",
    api: standards,
    description: "支持导入 XLSX 或 CSV 文件，按所属公司、标准名称和规范类型匹配，所属公司留空表示通用。",
    headers: ["标准名称", "规范类型", "状态", "规则内容", "正确示例", "错误示例", "备注", "所属公司"],
    example: [
      "DWD 层命名规范",
      "命名规范",
      "生效中",
      "DWD 层表名统一采用 dwd_业务域_主题 结构",
      "dwd_trade_order_detail_di",
      "table1",
      "用于建表命名统一",
      "",
    ],
    previewIndexes: [0, 1, 2],
    cells: (r) => [
      r.standard_name,
      r.standard_type,
      r.status,
      r.rule_content,
      r.positive_example ?? "",
      r.negative_example ?? "",
      r.note ?? "",
      r.company_name ?? "",
    ],
    parser(headers) {
      const scoped = headers.length === this.headers.length;
      checkHeaders(headers, scoped ? this.headers : this.headers.slice(0, -1));
      const lookup = scopeLookup(records(), (r) => JSON.stringify([r.standard_name, r.standard_type]), scoped);
      const seen = new Set<string>();
      return ([label, rawType, status, content, positive, negative, note, company], rowNo) => {
        const type = rawType || "其他";
        const { id: key, old, owner } = lookup(JSON.stringify([label, type]), company);
        if (old === null) return { label, reason: ambiguous };
        if (!label || !content) return { label, reason: "必填字段为空" };
        // 仅拦截同一文件内重复新增的标准，匹配已有标准的行会按顺序更新。
        if (!old && seen.has(key)) return { label, reason: `导入文件内标准重复：${label}/${type}` };
        seen.add(key);
        return {
          label,
          existingId: old?.id,
          payload: {
            ...metadata(old, rowNo),
            company_name: owner,
            standard_name: label,
            standard_type: type,
            status: status || "生效中",
            rule_content: content,
            positive_example: positive || null,
            negative_example: negative || null,
            note: note || null,
          },
        };
      };
    },
  };
}

export function metricSheet(records: () => MetricDefinition[]): SheetConfig<MetricDefinition> {
  return {
    name: "指标体系",
    api: metrics,
    description: "支持导入 XLSX 或 CSV 文件，按所属公司和指标英文名匹配，兼容旧模板。",
    headers: ["指标英文名", "中文名", "字段属性", "指标大类", "业务描述", "技术口径", "备注", "所属公司"],
    example: [
      "metric_pay_user_cnt",
      "成交用户数",
      "指标",
      "规模指标",
      "统计周期内产生有效支付订单的去重用户数",
      "count(distinct pay_user_id)",
      "用于交易规模分析",
      "",
    ],
    previewIndexes: [0, 1, 2],
    cells: (r) => [
      r.metric_code,
      r.metric_name,
      r.field_type,
      r.metric_category,
      r.definition,
      r.calculation_rule,
      r.note ?? "",
      r.company_name ?? "",
    ],
    parser(headers) {
      const compact = ["英文名", "中文名", "业务解释", "关键代码"].every((h, i) => headers[i] === h);
      const scoped = !compact && headers.length === this.headers.length;
      if (!compact) {
        // 旧版模板将第三列称为字段类型。
        if (headers[2] === "字段类型") headers[2] = "字段属性";
        checkHeaders(headers, scoped ? this.headers : this.headers.slice(0, -1));
      }
      const lookup = scopeLookup(records(), (r) => r.metric_code, scoped);
      const codes = new Set<string>();
      const names = new Set(records().map((r) => JSON.stringify([r.company_name || null, r.metric_name])));
      return (cells, rowNo) => {
        // 四列维度模板的“业务解释”和“关键代码”分别对应业务描述和技术口径。
        const [code, name, field, category, description, rule, note] = compact
          ? [cells[0], cells[1], "维度", "--", cells[2], cells[3], ""]
          : cells;
        const label = name || code;
        const { id, old, owner } = lookup(code, cells[7]);
        if (old === null) return { label, reason: ambiguous };
        const nameKey = JSON.stringify([owner, name]);
        if (!code || !name) return { label, reason: "必填字段为空" };
        if (!old && codes.has(id)) return { label, reason: "指标英文名已存在：" + code };
        if (!old && names.has(nameKey)) return { label, reason: "中文名已存在：" + name };
        codes.add(id);
        names.add(nameKey);
        return {
          label,
          existingId: old?.id,
          payload: {
            ...metadata(old, rowNo),
            company_name: owner,
            metric_code: code,
            metric_name: name,
            field_type: field || "指标",
            business_domain: old?.business_domain ?? "其他",
            metric_category: category || "--",
            definition: description || name + "，定义待补充",
            calculation_rule: rule || name + "，技术口径待补充",
            time_granularity: old?.time_granularity ?? "日",
            unit: old?.unit ?? null,
            note: note || null,
          },
        };
      };
    },
  };
}
