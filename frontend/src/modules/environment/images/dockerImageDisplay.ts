/**
 * 【页面名称】Docker 镜像管理
 * 【页面路径】环境管理->Docker 镜像管理
 * 【页面业务场景描述】将拉取状态与镜像清单匹配，统一展示镜像和层的大小、时间及执行结果。
 */
import type { DockerImage, ImageFilter, ImagePullItem, ImagePullTask } from "@/modules/environment/api/dockerImages";

export type ImageRow = DockerImage & { pull?: ImagePullItem };

export const pullStatus = {
  queued: { label: "等待中", type: "info" },
  running: { label: "拉取中", type: "primary" },
  success: { label: "已拉取", type: "success" },
  failed: { label: "拉取失败", type: "danger" },
  partial_failed: { label: "部分失败", type: "warning" },
} as const;

export function imageRows(catalog: DockerImage[], tasks: ImagePullTask[], filter: ImageFilter, page: number) {
  // 同一个镜像 ID 可以属于多个仓库、标签或服务器，按后端清单的唯一键匹配。
  const latest = new Map<string, ImageRow>();
  for (const task of tasks) {
    if (filter.serverId != null && task.serverId !== filter.serverId) continue;
    for (const item of task.items) {
      if (filter.imageName && item.key !== filter.imageName) continue;
      const key = `${task.serverId}/${item.image}`;
      if (latest.has(key)) continue;
      const split = item.image.lastIndexOf(":");
      const repository = item.image.slice(0, split);
      latest.set(key, {
        serverId: task.serverId, serverName: task.serverName, repository,
        imageName: repository.slice(repository.lastIndexOf("/") + 1), tag: item.image.slice(split + 1),
        size: null, createTime: null, pull: item,
      });
    }
  }

  const rows = catalog.map(image => {
    const key = `${image.serverId}/${image.repository}:${image.tag}`;
    const pull = latest.get(key)?.pull;
    latest.delete(key);
    return { ...image, pull };
  });
  // 尚无清单记录的拉取项置于首页，保留后端清单本身的分页和总数。
  if (page !== 1) return rows;
  const keyword = filter.keyword.toLowerCase();
  const extra = [...latest.values()].filter(row =>
    (row.pull?.status !== "success" || row.pull.syncWarning) &&
    [row.repository, row.tag].some(value => value.toLowerCase().includes(keyword)),
  );
  return [...extra, ...rows];
}

const dateTime = new Intl.DateTimeFormat("zh-CN", {
  year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false,
});

export function formatTime(value: string | null) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : dateTime.format(date);
}

export function formatSize(bytes: number | null) {
  if (bytes == null) return "—";
  const units = ["B", "KiB", "MiB", "GiB", "TiB"];
  let index = 0;
  while (bytes >= 1024 && index < units.length - 1) {
    bytes /= 1024;
    index++;
  }
  return `${Number(bytes.toFixed(2))} ${units[index]}`;
}
