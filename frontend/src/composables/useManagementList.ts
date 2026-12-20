/**
 * 【文件说明】根据页面筛选项生成选项、匹配规则和分页结果。
 * 【上游调用】EntityManagementPage.vue
 * 【模块依赖】Vue、types/management、utils/formOptions
 * 【应用场景】点击查询后应用条件，导出全部匹配行，表格只显示当前页。
 */
import { computed, ref, watch } from "vue";
import type { SearchField } from "@/types/management";
import { uniqueOptions } from "@/utils/formOptions";

export function useManagementList<Row>(rows: () => Row[], filters: SearchField<Row>[], pageSize = 10) {
  const currentPage = ref(1);
  const draft = ref(filters.map(() => ""));
  const applied = ref<string[]>([]);
  const options = computed(() =>
    filters.map((field) =>
      field.type === "select" ? (field.options ?? uniqueOptions(rows().flatMap(field.value))) : [],
    ),
  );
  const filteredRows = computed(() =>
    rows().filter((row) =>
      filters.every((field, i) => {
        const query = applied.value[i];
        if (!query) return true;
        const value = field.value(row);
        const exact = field.match ? field.match === "exact" : field.type === "select";
        return (Array.isArray(value) ? value : [value]).some((item) =>
          exact ? item.toLowerCase() === query : item.toLowerCase().includes(query),
        );
      }),
    ),
  );
  const pagedRows = computed(() => {
    const start = (currentPage.value - 1) * pageSize;
    return filteredRows.value.slice(start, start + pageSize);
  });

  watch(
    () => filteredRows.value.length,
    (count) => {
      currentPage.value = Math.min(currentPage.value, Math.max(1, Math.ceil(count / pageSize)));
    },
  );
  function search() {
    applied.value = draft.value.map((value) => value.trim().toLowerCase());
    currentPage.value = 1;
  }
  function resetSearch() {
    draft.value = filters.map(() => "");
    search();
  }
  return { draft, options, filteredRows, pagedRows, currentPage, pageSize, search, resetSearch };
}
