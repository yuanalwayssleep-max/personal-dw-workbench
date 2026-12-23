export interface Environment {
  id: number;
  environment_code: string;
  company_name: string;
  environment_name: string;
  environment_type: string;
  account_name: string | null;
  account_password: string | null;
  query_portal_url: string | null;
  network_mode: string;
  dialect: string;
  timezone: string;
  description: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface WorkspaceProject {
  repoId?: number | null;
  id: string;
  name: string;
  companyName: string;
  description: string;
  environmentIds: number[];
  updatedAt: string;
}

export interface ManagedCompany {
  companyName: string;
  projectCount: number;
  environmentCount: number;
  networkModes: string[];
  projectNames: string[];
  note?: string;
  updatedAt: string;
}
