export interface KnowledgeStandard {
  id: number;
  standard_name: string;
  standard_type: string;
  company_name: string | null;
  status: string;
  rule_content: string;
  positive_example: string | null;
  negative_example: string | null;
  note: string | null;
  project_ids: string[];
  project_names: string[];
  created_at: string;
  updated_at: string;
}

export interface BusinessGlossary {
  id: number;
  glossary_name: string;
  business_domain: string;
  company_name: string | null;
  definition: string;
  statistical_scope: string | null;
  data_source: string | null;
  note: string | null;
  project_ids: string[];
  project_names: string[];
  created_at: string;
  updated_at: string;
}

export interface MetricDefinition {
  id: number;
  metric_name: string;
  metric_code: string;
  field_type: string;
  business_domain: string;
  metric_category: string;
  company_name: string | null;
  definition: string;
  calculation_rule: string;
  time_granularity: string;
  unit: string | null;
  note: string | null;
  project_ids: string[];
  project_names: string[];
  created_at: string;
  updated_at: string;
}
