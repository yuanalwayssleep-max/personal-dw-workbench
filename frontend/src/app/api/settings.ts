/**
 * 【文件说明】管理公司、项目、环境及其关联关系。
 * 【上游调用】app/stores/workspace.ts、views/settings 下的管理页
 * 【模块依赖】entity.ts、client.ts、@/types/api
 * 【应用场景】公司更名、项目绑定环境、修改环境配置。
 */

import type { Environment, ManagedCompany, WorkspaceProject } from "@/app/types";
import { apiPost, apiPut } from "@/shared/http/client";
import { entityApi } from "@/shared/http/entity";

/** 公司以名称作为标识。重命名时用原名称定位记录，新名称放在请求体中。 */
export const companies = entityApi<ManagedCompany, string>("/companies");

export const projects = {
  ...entityApi<WorkspaceProject, string>("/projects"),
  /** 用字符串 ID 定位项目，只提交可编辑字段和关联环境的 ID 列表。 */
  update(id: string, { name, companyName, description, environmentIds, repoId }: WorkspaceProject) {
    return apiPut<WorkspaceProject, Omit<WorkspaceProject, "id" | "updatedAt">>(`/projects/${encodeURIComponent(id)}`, {
      name,
      companyName,
      description,
      environmentIds,
      repoId,
    });
  },
};

// 表单单独维护关联项目，提交环境信息时将选中的项目 ID 合并到 project_ids。
type EnvironmentInput = Environment & { project_ids: string[] };
type EnvironmentUpdate = Omit<EnvironmentInput, "id" | "environment_code" | "created_at" | "updated_at">;

export const environments = {
  ...entityApi<Environment>("/environments"),
  create(row: Environment, projectIds: string[]) {
    return apiPost<Environment, EnvironmentInput>("/environments", { ...row, project_ids: projectIds });
  },
  /** 更新时保留原环境编码，省略由后端维护的 ID 和时间戳。 */
  update(id: number, row: Environment, projectIds: string[]) {
    return apiPut<Environment, EnvironmentUpdate>(`/environments/${id}`, {
      company_name: row.company_name,
      environment_name: row.environment_name,
      environment_type: row.environment_type,
      account_name: row.account_name,
      account_password: row.account_password,
      query_portal_url: row.query_portal_url,
      network_mode: row.network_mode,
      dialect: row.dialect,
      timezone: row.timezone,
      description: row.description,
      is_active: row.is_active,
      project_ids: projectIds,
    });
  },
};
