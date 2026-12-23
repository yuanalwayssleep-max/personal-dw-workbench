/**
 * 【文件说明】集中管理菜单分组、图标和权限过滤。
 * 【上游调用】AppShell
 * 【模块依赖】页面路由和 Element Plus 图标
 * 【应用场景】按登录账号显示可访问菜单。
 */
import { pages, type SectionKey } from "./routes";
import {
  ChatDotRound,
  Cpu,
  Files,
  HomeFilled,
  FolderOpened,
  Management,
  Monitor,
  Setting,
} from "@element-plus/icons-vue";

const groups = {
  home: { icon: HomeFilled },
  agent: { icon: Cpu, label: "agent管理" },
  development: { icon: Management, label: "开发工作台" },
  "data-qa": { icon: ChatDotRound },
  sql: { icon: Monitor, label: "模型开发" },
  project: { icon: FolderOpened, label: "项目管理" },
  environment: { icon: Monitor, label: "环境管理" },
  support: { icon: Files, label: "知识库" },
  settings: { icon: Setting, label: "系统设置" },
} satisfies Record<SectionKey, { icon: typeof Monitor; label?: string }>;

const hiddenSections = new Set<SectionKey>(["sql"]);
// 这些分组只有一个可见页面时也保留二级菜单。
const alwaysShowSubmenu = new Set<SectionKey>(["agent", "development", "project"]);

export function menuSections(can: (permission: string) => boolean) {
  const visiblePages = pages.filter(({ meta }) => can(meta.permission));
  const visibleGroups = (Object.keys(groups) as SectionKey[]).filter((key) => !hiddenSections.has(key));
  return visibleGroups.flatMap((key) => {
    const group = groups[key];
    const items = visiblePages.filter((page) => page.meta.section === key);
    if (!items.length) return [];
    const hasSubmenu = alwaysShowSubmenu.has(key) || items.length > 1;
    const label = hasSubmenu && "label" in group ? group.label : items[0].meta.title;
    return [{ key, icon: group.icon, label, items, hasSubmenu }];
  });
}
