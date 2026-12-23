/**
 * 【页面名称】SQL管理
 * 【页面路径】模型开发->SQL管理
 * 【页面业务场景描述】切换查询、范围和页面时保留手中草稿，成功保存后再同步工作台。
 */
import { computed, onBeforeUnmount, ref, shallowRef, watch } from "vue";
import { onBeforeRouteLeave } from "vue-router";
import { ElMessage } from "element-plus";
import { isAxiosError } from "axios";
import { useResource } from "@/shared/composables/useResource";
import { sqlAssets, type SqlInput } from "@/modules/modeling/api/modeling";
import { useProjectScope, useProjectScopeGuard } from "@/app/composables/useProjectScope";
import { useEnvironmentScope } from "@/app/composables/useEnvironmentScope";
import type { SqlAsset } from "@/modules/modeling/types";

type Draft = {
  title: string;
  content: string;
  dialect: string;
  sql_type: string;
  summary: string;
  environment_id: number | null;
};
type CopyTarget = Pick<Draft, "title" | "environment_id">;

function fields(item: SqlAsset): Draft {
  const { title, content, dialect, sql_type, summary, environment_id } = item;
  return { title, content, dialect, sql_type, summary: summary ?? "", environment_id };
}

function matches(a: Draft, b: Draft) {
  return (Object.keys(a) as (keyof Draft)[]).every((key) => a[key] === b[key]);
}

export function useSqlLibrary() {
  const workspace = useEnvironmentScope();
  const environments = computed(() => workspace.scopedEnvironments);
  const { data: assets, error: loadError, loading, refresh } = useResource(sqlAssets.list, []);
  const sorted = computed(() => assets.value.filter(row => workspace.includes(row.environment_id)));
  const search = ref("");
  const starred = ref(false);
  const searched = computed(() => {
    const keyword = search.value.trim().toLowerCase();
    return sorted.value.filter((row) => !keyword ||
      row.title.toLowerCase().includes(keyword) || row.content.toLowerCase().includes(keyword));
  });
  const favorites = computed(() => searched.value.filter((row) => row.is_favorite));
  const visible = computed(() => starred.value ? favorites.value : searched.value);
  const saved = shallowRef<SqlAsset | null>(null);
  const baseline = shallowRef<Draft | null>(null);
  const draft = ref<Draft | null>(null);
  const dirty = computed(() => !!(draft.value && baseline.value && !matches(draft.value, baseline.value)));
  const hidden = computed(() => !!saved.value && !visible.value.some((row) => row.id === saved.value?.id));
  const revision = ref(0);
  const busy = ref<"save" | "copy" | "reload" | "favorite" | null>(null);
  const error = ref("");
  const copyError = ref("");
  const conflict = ref(false);
  const properties = ref(false);
  const confirmOpen = ref(false);
  const copyTarget = ref<CopyTarget | null>(null);
  let finish: ((leave: boolean) => void) | undefined;

  function clearFilter() {
    search.value = "";
    starred.value = false;
  }

  function open(item: SqlAsset | null, create = false) {
    const env = environments.value.length === 1 ? environments.value[0] : null;
    const blank = { title: "", content: "", sql_type: "analysis", dialect: env?.dialect ?? "",
      environment_id: env?.id ?? null, summary: "" };
    saved.value = item;
    baseline.value = item ? fields(item) : create ? blank : null;
    draft.value = baseline.value && { ...baseline.value };
    properties.value = create;
    error.value = "";
    conflict.value = false;
    revision.value++;
  }

  watch(useProjectScope().sources, () => {
    clearFilter();
    open(sorted.value[0] ?? null);
  }, { immediate: true });
  watch(sorted, (rows) => {
    if (!draft.value && rows.length) open(rows[0]);
  });

  function sync(item: SqlAsset) {
    assets.value = [item, ...assets.value.filter((row) => row.id !== item.id)]
      .sort((a, b) => b.updated_at.localeCompare(a.updated_at) || b.id - a.id);
  }

  function setEnvironment(id: number) {
    if (!draft.value || saved.value) return;
    draft.value.environment_id = id;
    draft.value.dialect = environments.value.find((env) => env.id === id)?.dialect ?? "";
  }

  // 若新建请求未收到响应，先核对新出现的记录，防止重试时重复新增。
  let uncertain: { input: SqlInput; known: Set<number> } | null = null;
  async function create(input: SqlInput) {
    if (uncertain) {
      const rows = await sqlAssets.list();
      assets.value = rows;
      const previous = uncertain;
      const found = rows.find((row) => !previous.known.has(row.id) && row.environment_id === previous.input.environment_id &&
        row.title === previous.input.title && row.content === previous.input.content);
      uncertain = null;
      if (found) {
        if (JSON.stringify(previous.input) === JSON.stringify(input)) return found;
        throw new Error("上次创建的 SQL 已保存，请核对列表后再提交修改。");
      }
    }
    const known = new Set(assets.value.map((row) => row.id));
    try {
      return await sqlAssets.create(input);
    } catch (cause) {
      if (isAxiosError(cause) && !cause.response) uncertain = { input, known };
      throw cause;
    }
  }

  async function save(asCopy = false): Promise<boolean> {
    if (busy.value || !draft.value) return false;
    const source = saved.value;
    if (source && !dirty.value && !asCopy) return true;
    const submitted = { ...draft.value };
    const target = asCopy ? copyTarget.value : submitted;
    if (!target) return false;
    const title = target.title.trim();
    const environment_id = target.environment_id;
    const dialect = submitted.dialect.trim();
    if (!title || title.length > 256 || !environment_id || !dialect || !submitted.content.trim()) {
      if (!dialect || !environment_id) properties.value = true;
      ElMessage.warning(!title || title.length > 256 ? "请填写 1 到 256 个字符的标题" :
        !environment_id ? "请选择所属环境" : !dialect ? "请填写 SQL 方言" : "请输入 SQL 正文");
      return false;
    }
    if (!environments.value.some((env) => env.id === environment_id)) {
      ElMessage.error("所选环境不在当前范围内");
      return false;
    }
    const body = { title, dialect, sql_type: submitted.sql_type, content: submitted.content,
      summary: submitted.summary.trim() || null, tags: source?.tags ?? null };
    busy.value = asCopy ? "copy" : "save";
    const failure = asCopy ? copyError : error;
    failure.value = "";
    try {
      const result = source && !asCopy
        ? await sqlAssets.update(source.id, { ...body, status: source.status, is_favorite: source.is_favorite,
            expected_updated_at: source.updated_at })
        : await create({ ...body, environment_id });
      sync(result);
      if (asCopy) {
        copyTarget.value = null;
        open(result);
      } else {
        // 保存中仍可继续输入。仅服务端确认的版本成为撤销、切换时的比较基准。
        saved.value = result;
        baseline.value = fields(result);
        if (matches(draft.value, submitted)) {
          draft.value = { ...baseline.value };
          properties.value = false;
        }
        conflict.value = false;
      }
      if ((!source || asCopy) && hidden.value) clearFilter();
      ElMessage.success(asCopy ? "已保存副本" : "SQL 已保存");
      return !dirty.value;
    } catch (cause) {
      if (!asCopy) conflict.value = isAxiosError(cause) && cause.response?.status === 409;
      failure.value = uncertain ? "未收到创建结果，重试时会先核对已保存记录。" :
        cause instanceof Error ? cause.message : "保存失败，请重试";
      return false;
    } finally {
      busy.value = null;
    }
  }

  async function favorite(row: SqlAsset) {
    if (busy.value) return;
    busy.value = "favorite";
    try {
      const updated = await sqlAssets.favorite(row.id, !row.is_favorite);
      sync(updated);
      if (saved.value?.id === row.id && baseline.value) {
        if (!matches(fields(updated), baseline.value)) {
          conflict.value = true;
          error.value = "服务器上的正文或属性已更新，请另存为或重新加载。";
        } else saved.value = updated;
      }
    } catch {
      ElMessage.error("收藏状态更新失败，请重试");
    } finally {
      busy.value = null;
    }
  }

  async function reload() {
    if (busy.value || !saved.value) return;
    busy.value = "reload";
    try {
      const result = await sqlAssets.get(saved.value.id);
      sync(result);
      open(result);
    } catch {
      error.value = "无法重新加载，原稿已保留。";
    } finally {
      busy.value = null;
    }
  }

  async function canLeave() {
    if (busy.value || finish || copyTarget.value) return false;
    if (!dirty.value) return true;
    confirmOpen.value = true;
    return new Promise<boolean>((resolve) => { finish = resolve; });
  }
  async function decide(action: "cancel" | "discard" | "save") {
    if (!finish || busy.value) return;
    const leave = action === "save" ? await save() : action === "discard";
    confirmOpen.value = false;
    finish(leave);
    finish = undefined;
  }
  async function choose(row: SqlAsset | null) {
    if (busy.value || finish) return false;
    if (row && saved.value?.id === row.id) return true;
    if (!await canLeave()) return false;
    open(row, !row);
    return true;
  }
  function beforeUnload(event: BeforeUnloadEvent) {
    if (!dirty.value && !copyTarget.value) return;
    event.preventDefault();
    event.returnValue = "";
  }
  function shortcut(event: KeyboardEvent) {
    if (!(event.metaKey || event.ctrlKey) || event.key.toLowerCase() !== "s") return;
    event.preventDefault();
    if (!event.repeat && !confirmOpen.value) void save(!!copyTarget.value);
  }
  useProjectScopeGuard(canLeave);
  onBeforeRouteLeave(canLeave);
  window.addEventListener("beforeunload", beforeUnload);
  window.addEventListener("keydown", shortcut);
  onBeforeUnmount(() => {
    finish?.(false);
    window.removeEventListener("beforeunload", beforeUnload);
    window.removeEventListener("keydown", shortcut);
  });
  return { loadError, loading, refresh, environments, searched, favorites, visible, hidden, draft, saved, dirty, search, starred, revision,
    error, copyError, conflict, properties, confirmOpen, copyTarget, busy, choose, decide, setEnvironment,
    save, favorite, reload, clearFilter };
}
