/**
 * 【页面名称】代码仓库、开发任务管理
 * 【页面路径】项目管理->代码仓库、开发工作台->开发任务管理
 * 【页面业务场景描述】登记、查询和同步代码仓库，为项目绑定及新建开发任务提供仓库选项。
 */
import { apiDelete, apiGet, apiPost, apiPut, getItems } from "@/shared/http/client";

export interface CodeRepo {
  id: number;
  repoUrl: string;
  projectDesc: string;
  defaultBranch: string;
  hasAccessToken: boolean;
  syncStatus: "WAITING" | "SYNCING" | "SUCCESS" | "FAILED";
  failReason: string | null;
  lastSyncTime: string | null;
  createdTime: string;
  updatedTime: string;
}

type RepoEdit = { projectDesc: string; defaultBranch?: string; accessToken?: string; clearAccessToken?: boolean };
type RepoCreate = RepoEdit & { repoUrl: string };
type RepoPage = { list: CodeRepo[]; total: number };
const path = "/code-repo";

export const codeRepoApi = {
  options: (signal: AbortSignal) => getItems<Pick<CodeRepo, "id" | "projectDesc" | "repoUrl">>(path + "/options", signal),
  list(keyword: string, page: number, size: number, signal?: AbortSignal) {
    const query = new URLSearchParams({ keyword, page: String(page), size: String(size) });
    return apiGet<RepoPage>(`${path}?${query}`, 15000, signal);
  },
  create: (body: RepoCreate) => apiPost<CodeRepo, RepoCreate>(path, body),
  edit: (id: number, body: RepoEdit) => apiPut<CodeRepo, RepoEdit>(`${path}/${id}`, body),
  sync: (id: number) => apiPost<CodeRepo, undefined>(`${path}/${id}/sync`, undefined),
  remove: (id: number) => apiDelete(`${path}/${id}`),
};

export { requestErrorMessage as codeRepoError } from "@/shared/http/client";

export type CodeRepoOption = Pick<CodeRepo, "id" | "repoUrl" | "defaultBranch">;

export async function listCodeRepoOptions(keyword: string, signal: AbortSignal): Promise<CodeRepoOption[]> {
  const { list } = await codeRepoApi.list(keyword, 1, 100, signal);
  return list.map(({ id, repoUrl, defaultBranch }) => ({ id, repoUrl, defaultBranch }));
}
