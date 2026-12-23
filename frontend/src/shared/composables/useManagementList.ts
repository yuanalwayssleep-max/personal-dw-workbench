/**
 * 【文件说明】生成筛选选项，将匹配记录按首列升序排列后分页。
 * 【上游调用】EntityManagementPage.vue
 * 【模块依赖】Vue、types/management、utils/formOptions
 * 【应用场景】点击查询后应用条件，导出全部匹配行，表格只显示当前页。
 */
import { computed, ref, watch } from "vue";
import type { ManagementColumn, SearchField } from "@/shared/types/management";
import { uniqueOptions } from "@/shared/utils/formOptions";

const collator = new Intl.Collator("zh-CN", { numeric: true, sensitivity: "base" });

export function useManagementList<Row>(
  rows: () => Row[],
  filters: SearchField<Row>[],
  firstColumn: ManagementColumn<Row> | undefined,
  pageSize = 10,
) {
  const currentPage = ref(1);
  const draft = ref(filters.map(() => ""));
  const applied = ref<string[]>([]);
  const options = computed(() =>
    filters.map((field) =>
      field.type === "select" ? (field.options ?? uniqueOptions(rows().flatMap(field.value))) : [],
    ),
  );
  const filteredRows = computed(() => {
    const matches = rows().filter((row) =>
      filters.every((field, i) => {
        const query = applied.value[i];
        if (!query) return true;
        const value = field.value(row);
        const exact = field.match ? field.match === "exact" : field.type === "select";
        return (Array.isArray(value) ? value : [value]).some((item) =>
          exact ? item.toLowerCase() === query : item.toLowerCase().includes(query),
        );
      }),
    );
    if (!firstColumn) return matches;
    // 仅排序筛选产生的新数组，保留工作区原始顺序，导出和分页共用这一结果。
    return matches.sort((a, b) => {
      const left = firstColumn.getValue(a);
      const right = firstColumn.getValue(b);
      if (left == null || left === "") return right == null || right === "" ? 0 : 1;
      if (right == null || right === "") return -1;
      if (typeof left === "number" && typeof right === "number") return left - right;
      return collator.compare(String(left), String(right));
    });
  });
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
