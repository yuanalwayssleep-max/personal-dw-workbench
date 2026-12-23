export interface SqlAsset {
  id: number;
  environment_id: number;
  title: string;
  sql_type: string;
  content: string;
  dialect: string;
  summary: string | null;
  tags: Record<string, string> | null;
  is_favorite: boolean;
  status: string;
  source_type: string;
  created_at: string;
  updated_at: string;
}

export interface WarehouseModel {
  id: number;
  company_name: string;
  project_ids: string[];
  project_names: string[];
  model_code: string;
  model_name: string;
  model_database_name: string;
  model_table_name: string;
  model_business_domain: string;
  model_data_domain: string;
  model_layer: string;
  layer: string;
  subject_domain: string;
  model_type: string;
  storage_type: string;
  table_name: string;
  table_description: string;
  partition_field: string | null;
  owner: string;
  status: string;
  tags: string[];
  schedule_cycle: string;
  refresh_mode: string;
  core_metric: string | null;
  remark: string | null;
  created_at: string;
  updated_at: string;
}
