/**
 * 【页面名称】需求分析
 * 【页面路径】需求分析
 * 【页面业务场景描述】在当前公司和项目下搜索需求，维护各分类的分页、计数和展开状态。
 */
import { onBeforeUnmount, reactive } from "vue";
import { requirements } from "@/api/requirements";
import { useWorkspaceStore } from "@/stores/workspace";
import type { RequirementCategory, RequirementSummary } from "@/types/requirement";

export const requirementPageSize = 12;
export const requirementCategories: { code: RequirementCategory; label: string }[] = [
  { code: "business", label: "业务需求" },
  { code: "data", label: "数据需求" },
  { code: "technical", label: "技术需求" },
];

export interface RequirementGroup {
  code: RequirementCategory;
  label: string;
  page: number;
  total: number;
  completedTotal: number;
  items: RequirementSummary[];
}

function emptyGroups(): RequirementGroup[] {
  return requirementCategories.map(group => ({ ...group, page: 1, total: 0, completedTotal: 0, items: [] }));
}

export function useRequirementList(onError: (error: unknown) => void) {
  const workspace = useWorkspaceStore();
  const list = reactive({
    groups: emptyGroups(),
    expandedGroups: [] as RequirementCategory[],
    search: "",
    loading: false,
  });
  let initialized = false;
  let sequence = 0;
  let timer: ReturnType<typeof setTimeout>;

  function resetList() {
    list.groups = emptyGroups();
    list.expandedGroups = [];
    initialized = false;
  }

  async function loadList(): Promise<RequirementSummary | undefined> {
    clearTimeout(timer);
    const serial = ++sequence;
    const { activeCompanyName, activeProjectId } = workspace;
    if (!activeCompanyName) {
      resetList();
      list.loading = false;
      return;
    }

    list.loading = true;
    try {
      const params = new URLSearchParams({ company_name: activeCompanyName, page_size: String(requirementPageSize) });
      if (activeProjectId) params.set("project_id", activeProjectId);
      if (list.search.trim()) params.set("keyword", list.search.trim());

      const groups = await Promise.all(list.groups.map(async ({ code, label, page }) => {
        const query = new URLSearchParams(params);
        query.set("category", code);
        query.set("page", String(page));
        const { items, total, completed_total } = await requirements.list(query);
        return { code, label, page, items, total, completedTotal: completed_total };
      }));
      if (serial !== sequence || activeCompanyName !== workspace.activeCompanyName || activeProjectId !== workspace.activeProjectId) return;

      // 删除末页最后一条后，回到有效页再选择记录。
      let corrected = false;
      for (const group of groups) {
        const last = Math.max(1, Math.ceil(group.total / requirementPageSize));
        if (group.page > last) {
          group.page = last;
          corrected = true;
        }
      }
      list.groups = groups;
      if (corrected) return await loadList();
      if (!initialized || list.search.trim()) {
        list.expandedGroups = groups.filter(group => group.total > 0).map(group => group.code);
        initialized = true;
      }
      return groups.find(group => group.items.length)?.items[0];
    } catch (error) {
      if (serial === sequence) onError(error);
    } finally {
      if (serial === sequence) list.loading = false;
    }
  }

  function setSearch(value: string) {
    list.search = value;
    for (const group of list.groups) group.page = 1;
    initialized = false;
    ++sequence;
    clearTimeout(timer);
    timer = setTimeout(loadList, 250);
  }

  onBeforeUnmount(() => {
    ++sequence;
    clearTimeout(timer);
  });
  return { list, loadList, resetList, setSearch };
}
