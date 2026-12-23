/**
 * 【文件说明】查询 Docker 镜像与层明细，删除镜像标签，跟踪拉取批次。
 * 【上游调用】Docker 镜像管理页面、拉取弹窗、拉取记录、明细抽屉及 stores/dockerImagePulls.ts
 * 【模块依赖】shared/http/client.ts、api/servers.ts、types/api
 * 【应用场景】筛选镜像、查看层记录、在指定服务器拉取预设镜像和恢复任务进度。
 */
import { unwrapCompatible as unwrap } from "@/shared/http/response";
import { apiDeleteRaw, apiGetRaw, apiPost, apiPostRaw } from "@/shared/http/client";
import { servers, type ServerOption } from "./servers";
import type { ApiResponse } from "@/shared/types/api";

export type ImageServer = Pick<ServerOption, "id" | "name">;
export interface DockerImage {
  id?: number;
  imageId?: string | null;
  imageName: string;
  tag: string;
  serverId: number;
  serverName: string;
  size: number | null;
  createTime: string | null;
  repository: string;
}
export interface ImageLayer {
  layerOrder: number;
  layerDigest: string;
  layerSize: number | null;
  createTime: string | null;
}
export interface ImageFilter {
  serverId?: number;
  keyword: string;
  imageName?: string;
}
export interface ImagePage<T> {
  total: number;
  pageNo: number;
  pageSize: number;
  list: T[];
}
export const imagePageSize = 20;
export const missingImage = "该镜像不存在或已被删除，请刷新列表后重试";
export interface ImagePreset {
  key: string;
  label: string;
}
export interface ImagePullItem extends ImagePreset {
  image: string;
  status: "queued" | "running" | "success" | "failed";
  message: string;
  syncWarning?: string;
  durationMs: number | null;
  finishedAt: string | null;
}
export interface ImagePullTask {
  taskId: number;
  status: ImagePullItem["status"] | "partial_failed";
  createdBy: number;
  createdAt: string;
  finishedAt: string | null;
  serverId: number;
  serverName: string;
  items: ImagePullItem[];
  totalCount: number;
  queuedCount: number;
  runningCount: number;
  successCount: number;
  failCount: number;
}
type PullSubmission = ({ success: true } & ImagePullTask) | { success: false; message: string };

const root = "/env/docker-image";
type Result<T> = T | ApiResponse<T>;

export const dockerImages = {
  async list(filter: ImageFilter, pageNo: number, signal: AbortSignal) {
    const query = new URLSearchParams({ pageNo: String(pageNo), pageSize: String(imagePageSize) });
    if (filter.serverId != null) query.set("serverId", String(filter.serverId));
    if (filter.keyword) query.set("keyword", filter.keyword);
    if (filter.imageName) query.set("imageName", filter.imageName);
    return unwrap(await apiGetRaw<ApiResponse<ImagePage<DockerImage>>>(`/docker/image/list?${query}`, 15000, signal));
  },
  sync(serverId: number) {
    return apiPost<{ serverId: number; count: number }, { serverId: number }>("/docker/image/sync", { serverId }, 135000);
  },
  async remove(id: number, imageId: string) {
    // 同一摘要可以有多个标签，行号定位具体标签，摘要防止误删已变更的镜像。
    const query = new URLSearchParams({ imageId });
    const response = await apiDeleteRaw<ApiResponse<null>>(`/docker/image/${id}?${query}`, 60000);
    unwrap(response);
  },
  async layers(imageId: string, pageNo: number, signal: AbortSignal) {
    const query = new URLSearchParams({ imageId, pageNo: String(pageNo), pageSize: String(imagePageSize) });
    const response = await apiGetRaw<ApiResponse<ImagePage<ImageLayer>>>(
      `/docker/image/layer-detail?${query}`, 15000, signal,
    );
    if (response.code === 40401) throw new Error(missingImage);
    return unwrap(response);
  },
  async servers() {
    // options 只包含已启用的服务器，这里与服务器管理的完整列表保持一致。
    const choices = new Map<number, ImageServer>();
    const size = 100;
    for (let page = 1; ; page++) {
      const { items, total } = await servers.list({ keyword: "" }, page, size);
      for (const { id, name } of items) choices.set(id, { id, name });
      if (!items.length || page * size >= total) return [...choices.values()];
    }
  },
  async presets() {
    const response = await apiGetRaw<Result<{ presets: ImagePreset[] }>>(`${root}/presets`, 15000);
    return unwrap(response).presets;
  },
  async pull(serverId: number, images: string[]) {
    const result = unwrap(await apiPostRaw<Result<PullSubmission>>(`${root}/pull`, { serverId, images }, 15000));
    if (!result.success) throw new Error(result.message || "拉取任务提交失败");
    return result;
  },
  async pullTasks(pageNo: number, signal: AbortSignal, serverId?: number, activeOnly = false) {
    const query = new URLSearchParams({ pageNo: String(pageNo), pageSize: String(activeOnly ? 200 : imagePageSize) });
    if (serverId != null) query.set("serverId", String(serverId));
    if (activeOnly) query.set("activeOnly", "true");
    return unwrap(await apiGetRaw<ApiResponse<ImagePage<ImagePullTask>>>(`${root}/pull-tasks?${query}`, 15000, signal));
  },
  async pullTask(taskId: number, signal: AbortSignal) {
    return unwrap(await apiGetRaw<ApiResponse<ImagePullTask>>(`${root}/pull-tasks/${taskId}`, 15000, signal));
  },
};
