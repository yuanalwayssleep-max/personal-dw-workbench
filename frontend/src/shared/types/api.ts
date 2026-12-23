export interface EntityHistoryEntry {
  id: number;
  entity_type: string;
  entity_key: string;
  action: string;
  title: string;
  description: string;
  created_at: string;
}

export interface ApiResponse<T> {
  code: number;
  message: string;
  data: T;
}
