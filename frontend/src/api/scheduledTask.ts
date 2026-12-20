/**
 * 【文件说明】封装任务配置和定时策略的查询、保存、启停和删除接口。
 * 【上游调用】useScheduledTasks.ts、TaskConfigDialog.vue、CronJobDialog.vue、ScheduledTaskDialog.vue
 * 【模块依赖】api/client.ts、Axios
 * 【应用场景】编辑执行参数和调度策略，查看最近一次触发结果。
 */
import { isAxiosError } from "axios";
import { apiDelete, apiGet, apiPost, apiPut, type ApiErrorBody } from "./client";

interface Execution {
  id: number;
  status: 0 | 1;
  lastExecTime: string | null;
  lastExecStatus: "SUCCESS" | "FAIL" | "SKIP" | null;
  lastError: string | null;
}

export interface TaskConfig extends Execution {
  taskName: string;
  taskType: "SQL" | "FETCH";
  description: string | null;
}

export type EnabledTask = Pick<TaskConfig, "id" | "taskName">;
type TaskDetail = TaskConfig & {
  datasourceUrl: string | null;
  sqlText: string | null;
  fetchUrl: string | null;
  httpMethod: "GET";
};

type TaskInput = { taskName: string; description: string } & (
  | { taskType: "SQL"; datasourceUrl: string; sqlText: string }
  | { taskType: "FETCH"; fetchUrl: string; httpMethod: "GET" }
);

export interface CronJob extends Execution {
  jobName: string;
  taskId: number;
  taskName: string;
  cronExpr: string;
}
type CronInput = Pick<CronJob, "jobName" | "taskId" | "cronExpr">;
export type ScheduledRow = TaskConfig | CronJob;

function scheduleApi<Row, Detail, Input>(path: string) {
  return {
    list(page: number, size: number, keyword: string) {
      const params = new URLSearchParams({ page: String(page), size: String(size) });
      if (keyword) params.set("keyword", keyword);
      return apiGet<{ list: Row[]; total: number }>(`${path}/list?${params}`, 15000);
    },
    detail: (id: number) => apiGet<Detail>(`${path}/${id}`, 15000),
    save(id: number | undefined, input: Input) {
      if (id === undefined) return apiPost<{ id: number }, Input>(`${path}/create`, input);
      return apiPut<null, Input & { id: number }>(`${path}/update`, { ...input, id });
    },
    status: (id: number, status: 0 | 1) =>
      apiPut<null, { status: 0 | 1 }>(`${path}/${id}/status`, { status }),
    remove: (id: number) => apiDelete(`${path}/${id}`),
  };
}

export const taskConfigApi = {
  ...scheduleApi<TaskConfig, TaskDetail, TaskInput>("/task-config"),
  options: () => apiGet<EnabledTask[]>("/task-config/enabled-options", 15000),
};
export const cronJobApi = scheduleApi<CronJob, CronJob, CronInput>("/cron-job");

export function scheduleError(error: unknown, fallback: string) {
  if (!isAxiosError<ApiErrorBody>(error)) return fallback;
  const detail = error.response?.data?.detail;
  if (Array.isArray(detail)) return detail[0]?.msg?.replace(/^Value error, /, "") || fallback;
  return (typeof detail === "string" ? detail : detail?.message) || error.response?.data?.message || fallback;
}
