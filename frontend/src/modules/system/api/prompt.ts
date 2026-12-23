/**
 * 【文件说明】封装系统提示词的编号升序分页、分类查询及增删改接口。
 * 【上游调用】PromptManagementPage.vue、PromptDialog.vue
 * 【模块依赖】shared/http/client.ts、Axios
 * 【应用场景】按开发工作台的两级节点维护系统提示词，解析服务端表单校验结果。
 */
import { isAxiosError } from "axios";
import { apiDelete, apiGet, apiPost, apiPut, type ApiErrorBody } from "@/shared/http/client";

export interface PromptInput {
  catL1Id: string;
  catL2Id: string;
  content: string;
}
export interface PromptRecord extends PromptInput {
  id: number;
  catL1Name: string;
  catL2Name: string;
  createTime: string;
  updateTime: string;
  createBy: string;
}
export interface PromptCategory {
  id: string;
  name: string;
}

const path = "/setting/prompt";
export const promptApi = {
  list(pageNo: number, pageSize: number, signal?: AbortSignal) {
    return apiGet<{ records: PromptRecord[]; total: number }>(
      `${path}/list?pageNo=${pageNo}&pageSize=${pageSize}&sort=id_asc`, 15000, signal,
    );
  },
  async categories(parentId?: string, signal?: AbortSignal) {
    const query = parentId ? `level=2&parentId=${encodeURIComponent(parentId)}` : "level=1";
    const result = await apiGet<{ options: PromptCategory[] }>(`${path}/category?${query}`, 15000, signal);
    return result.options;
  },
  create: (body: PromptInput) => apiPost<{ id: number }, PromptInput>(path, body, 15000),
  update: (id: number, body: PromptInput) => apiPut<boolean, PromptInput>(`${path}/${id}`, body, 15000),
  remove: (id: number) => apiDelete(`${path}/${id}`),
};

export function promptFieldErrors(error: unknown): Partial<Record<keyof PromptInput, string>> {
  const detail = isAxiosError<ApiErrorBody>(error) ? error.response?.data?.detail : undefined;
  return detail && typeof detail === "object" && !Array.isArray(detail) ? detail.fields ?? {} : {};
}
