/**
 * 【文件说明】封装代码仓库登记、分页查询和手动同步接口。
 * 【上游调用】useCodeRepos.ts、CodeRepoDialog.vue
 * 【模块依赖】api/client.ts、Axios
 * 【应用场景】管理全局仓库登记，获取后台同步状态和失败原因。
 */
import { isAxiosError } from "axios";
import { apiDelete, apiGet, apiPost, apiPut, type ApiErrorBody } from "./client";

export interface CodeRepo {
  id: number;
  repoUrl: string;
  projectDesc: string;
  defaultBranch: string;
  syncStatus: "WAITING" | "SYNCING" | "SUCCESS" | "FAILED";
  failReason: string | null;
  lastSyncTime: string | null;
  createdTime: string;
  updatedTime: string;
}

type RepoEdit = { projectDesc: string; defaultBranch?: string };
type RepoCreate = RepoEdit & { repoUrl: string };
type RepoPage = { list: CodeRepo[]; total: number };
const path = "/code-repo";

export const codeRepoApi = {
  list(keyword: string, page: number, size: number) {
    const query = new URLSearchParams({ keyword, page: String(page), size: String(size) });
    return apiGet<RepoPage>(`${path}?${query}`, 15000);
  },
  create: (body: RepoCreate) => apiPost<CodeRepo, RepoCreate>(path, body),
  edit: (id: number, body: RepoEdit) => apiPut<CodeRepo, RepoEdit>(`${path}/${id}`, body),
  sync: (id: number) => apiPost<CodeRepo, undefined>(`${path}/${id}/sync`, undefined),
  remove: (id: number) => apiDelete(`${path}/${id}`),
};

export function codeRepoError(error: unknown, fallback: string) {
  if (!isAxiosError<ApiErrorBody>(error) || !error.response?.data?.detail) return fallback;
  return error.message.replace(/^Value error, /, "");
}
