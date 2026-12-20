/**
 * 【页面名称】需求分析
 * 【页面路径】需求分析
 * 【页面业务场景描述】协调需求选择、编辑保护、四阶段自动执行和生成进度轮询。
 */
import { computed, onBeforeUnmount, ref, watch, type Ref } from "vue";
import { onBeforeRouteLeave } from "vue-router";
import { ElMessage } from "element-plus";
import { requirements } from "@/api/requirements";
import { useWorkspaceStore } from "@/stores/workspace";
import type {
  NodeCode, NodeStatus, RequirementCategory, RequirementCommand, RequirementCreate,
  RequirementDetail, RequirementText, RequirementTemplate,
} from "@/types/requirement";
import { useRequirementList } from "./useRequirementList";

export function isEditableStatus(status?: NodeStatus) {
  return status !== undefined && ["idle", "completed", "failed"].includes(status);
}

export const newKey = () => globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random().toString(36).slice(2)}`;

export function useRequirementWorkflow(interactionLocked: Readonly<Ref<boolean>>) {
  const workspace = useWorkspaceStore();
  const templates = ref<RequirementTemplate[]>([]);
  const { list, loadList: fetchGroups, resetList, setSearch } = useRequirementList(failure);
  const category = ref<RequirementCategory>("business");
  const detail = ref<RequirementDetail | null>(null);
  const code = ref<NodeCode>("requirement_proposal");
  const draft = ref<RequirementText>({ sections: {}, supplementary_materials: "", resources: [] });
  const baseline = ref("");
  const busy = ref("");
  const error = ref("");
  const serverCopy = ref<RequirementDetail | null>(null);
  const operator = ref("");
  const confirmOpen = ref(false);
  let finish: ((value: boolean) => void) | undefined;
  let sequence = 0;
  let retry: { operation: string; signature: string; key: string } | undefined;

  const node = computed(() => detail.value?.nodes.find(n => n.node_code === code.value) ?? null);
  const template = computed(() => templates.value.find(item => item.code === code.value));
  const generating = computed(() => detail.value?.pipeline?.status === "running"
    || !!detail.value?.nodes.some(n => n.generation?.status === "running"));
  const editable = computed(() => detail.value?.status !== "archived" && !generating.value && isEditableStatus(node.value?.status)
    && !!detail.value?.nodes.slice(0, (node.value?.sort_order ?? 1) - 1).every(n => n.status === "completed"));
  const dirty = computed(() => !!node.value && JSON.stringify(draft.value) !== baseline.value);

  function open(result: RequirementDetail, selected = code.value) {
    if (detail.value?.id !== result.id && !list.expandedGroups.includes(result.category)) {
      list.expandedGroups.push(result.category);
    }
    category.value = result.category;
    if (!operator.value.trim()) operator.value = result.owner;
    detail.value = result;
    code.value = selected;
    const n = result.nodes.find((item) => item.node_code === selected)!;
    draft.value = { sections: { ...n.draft_sections }, supplementary_materials: n.supplementary_materials,
      resources: n.resource_snapshot.map(({ kind, id }) => ({ kind, id })) };
    baseline.value = JSON.stringify(draft.value);
    error.value = "";
    serverCopy.value = null;
  }
  function command(operation: string, extra: Record<string, unknown> = {}): RequirementCommand {
    const signature = JSON.stringify([detail.value?.id, code.value, detail.value?.revision, operator.value.trim(), extra]);
    // 响应丢失时，重试同一内容沿用原幂等键；内容改变后才创建新请求。
    if (!retry || retry.operation !== operation || retry.signature !== signature) retry = { operation, signature, key: newKey() };
    return { expected_revision: detail.value!.revision, operator: operator.value.trim(), idempotency_key: retry.key };
  }

  function failure(e: unknown) {
    error.value = e instanceof Error ? e.message : "操作失败，请重试";
  }

  async function loadList(selectFirst = false) {
    const first = await fetchGroups();
    if (selectFirst && first) await choose(first.id, false);
  }

  function changePage(code: RequirementCategory, page: number) {
    const group = list.groups.find(item => item.code === code);
    if (!group || group.page === page) return;
    group.page = page;
    void loadList(!detail.value);
  }

  async function create(input: RequirementCreate) {
    const result = await requirements.create(input);
    operator.value = result.owner;
    open(result, result.current_node);
    if (list.search) setSearch("");
    const group = list.groups.find(item => item.code === result.category);
    if (group) group.page = 1;
    void loadList();
    if (result.pipeline?.status === "running") {
      ElMessage.success(`需求已创建，${result.pipeline.message}`);
    } else if (result.status === "idle") {
      ElMessage.success("需求已创建，请填写需求提示词后点击更新");
    }
  }

  async function choose(id: number, protect = true) {
    if (busy.value || detail.value?.id === id) return true;
    if (protect && !await canLeave()) return false;
    const serial = ++sequence;
    busy.value = "load";
    try {
      const result = await requirements.get(id);
      if (serial !== sequence) return false;
      open(result, result.current_node);
      return true;
    } catch (e) { failure(e); return false; }
    finally { if (serial === sequence) busy.value = ""; }
  }

  async function selectNode(selected: NodeCode) {
    if (!detail.value || code.value === selected || !await canLeave()) return false;
    open(detail.value, selected);
    return true;
  }

  async function rename(id: number, title: string) {
    if (busy.value || generating.value) return;
    if (detail.value?.id === id && dirty.value && !await save()) return;
    busy.value = 'rename';
    try {
      const current = await requirements.get(id);
      const result = await requirements.rename(id, { title, expected_revision: current.revision,
        operator: operator.value.trim() || current.owner, idempotency_key: newKey() });
      if (detail.value?.id === id) open(result);
      await loadList();
      ElMessage.success('需求名称已修改');
    } catch (e) { failure(e); }
    finally { busy.value = ''; }
  }

  async function remove(id: number) {
    if (busy.value || generating.value) return;
    const selected = detail.value?.id === id;
    if (selected && !await canLeave()) return;
    busy.value = 'delete';
    let deleted = false;
    try {
      const current = await requirements.get(id);
      await requirements.remove(id, { expected_revision: current.revision,
        operator: operator.value.trim() || current.owner, idempotency_key: newKey() });
      if (selected) {
        detail.value = null; baseline.value = ''; serverCopy.value = null;
        draft.value = { sections: {}, supplementary_materials: '', resources: [] };
      }
      error.value = ''; deleted = true;
      ElMessage.success('需求已删除');
    } catch (e) { failure(e); }
    finally { busy.value = ''; }
    if (deleted) await loadList(selected);
  }

  async function update(advance = false) {
    if (busy.value || !editable.value || !detail.value || !node.value || !template.value) return false;
    if (!operator.value.trim()) { ElMessage.warning("请填写本次操作人"); return false; }
    if (template.value.sections.some(part => !draft.value.sections[part.key]?.trim())) {
      ElMessage.warning("请填写全部章节后更新");
      return false;
    }
    busy.value = "update";
    const extra = { ...JSON.parse(JSON.stringify(draft.value)) as RequirementText,
      output_version_id: node.value.current_output_version_id };
    try {
      const result = await requirements.update(detail.value.id, code.value, { ...extra, ...command("update", extra) });
      open(result, advance ? result.current_node : code.value);
      retry = undefined;
      void loadList();
      ElMessage.success(result.pipeline?.status === "running" ? "文本已更新，正在自动执行后续节点" : "文本已更新");
      return true;
    } catch (e) { failure(e); return false; }
    finally { busy.value = ""; }
  }

  async function save() { return update(false); }

  async function advise(instruction: string) {
    if (busy.value || !editable.value || !detail.value || !node.value) return false;
    const extra = { ...JSON.parse(JSON.stringify(draft.value)) as RequirementText,
      output_version_id: node.value.current_output_version_id, instruction: instruction.trim() };
    busy.value = 'advice';
    error.value = '';
    try {
      const result = await requirements.advice(detail.value.id, code.value, { ...extra, ...command('advice', extra) });
      void loadList();
      if (result.generation?.status !== 'succeeded') {
        detail.value = result;
        error.value = result.generation?.message || '优化失败，原文已保留';
        return false;
      }
      open(result);
      retry = undefined;
      ElMessage.success('已根据人工建议优化当前文档');
      return true;
    } catch (e) { failure(e); return false; }
    finally { busy.value = ''; }
  }

  async function archive() {
    if (!detail.value || busy.value || generating.value || !await canLeave()) return;
    if (generating.value) return;
    busy.value = 'archive';
    try {
      const result = await requirements.archive(detail.value.id, command('archive'));
      open(result);
      retry = undefined;
      void loadList();
      ElMessage.success('需求已归档，状态为已完成');
    } catch (e) { failure(e); }
    finally { busy.value = ''; }
  }

  async function stageAction(selected: NodeCode) {
    if (busy.value || generating.value) return;
    if (code.value !== selected && !await selectNode(selected)) return;
    await update(true);
  }

  async function compareServer() {
    if (!detail.value || busy.value) return;
    busy.value = "compare";
    try { serverCopy.value = await requirements.get(detail.value.id); }
    catch (e) { failure(e); }
    finally { busy.value = ""; }
  }

  async function useServerCopy() {
    const snapshot = serverCopy.value;
    if (snapshot && await canLeave()) open(snapshot);
  }

  async function canLeave() {
    if (busy.value || (generating.value && detail.value?.pipeline?.status !== 'running') || finish || interactionLocked.value) return false;
    if (!dirty.value) return true;
    confirmOpen.value = true;
    return new Promise<boolean>((resolve) => { finish = resolve; });
  }

  async function decide(action: "save" | "discard" | "cancel") {
    if (!finish || busy.value) return;
    if (action === "save" && !await save()) return;
    if (action === "discard" && baseline.value) draft.value = JSON.parse(baseline.value) as RequirementText;
    const resolve = finish;
    finish = undefined; confirmOpen.value = false;
    resolve(action !== "cancel");
  }
  function beforeUnload(e: BeforeUnloadEvent) { if (dirty.value || busy.value || generating.value || interactionLocked.value) { e.preventDefault(); e.returnValue = ""; } }
  function shortcut(e: KeyboardEvent) {
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "s") { e.preventDefault(); if (!e.repeat) void save(); }
  }
  const release = workspace.registerScopeGuard(canLeave);
  onBeforeRouteLeave(canLeave);
  window.addEventListener("beforeunload", beforeUnload);
  window.addEventListener("keydown", shortcut);
  watch(() => [workspace.activeCompanyName, workspace.activeProjectId], () => {
    ++sequence; busy.value = ""; detail.value = null; baseline.value = "";
    category.value = 'business';
    resetList();
    void loadList(true);
  }, { immediate: true });
  void requirements.templates().then(items => { templates.value = items; }).catch(failure);
  const poll = setInterval(async () => {
    if (!detail.value || !generating.value || busy.value || dirty.value || interactionLocked.value) return;
    const id = detail.value.id, selected = code.value;
    try {
      const result = await requirements.get(id);
      if (detail.value?.id === id && code.value === selected && !dirty.value && !busy.value) {
        const follow = detail.value.pipeline?.status === 'running' && selected === detail.value.current_node;
        open(result, follow ? result.current_node : selected);
        if (result.pipeline?.status !== 'running') void loadList();
      }
    } catch { /* 已保存需求仍保留，连接恢复后下一轮继续查询。 */ }
  }, 2000);
  onBeforeUnmount(() => {
    ++sequence;
    clearInterval(poll);
    release();
    finish?.(false);
    window.removeEventListener("beforeunload", beforeUnload);
    window.removeEventListener("keydown", shortcut);
  });

  return {
    list, setSearch, changePage, loadList, choose, create, rename, remove, category, operator,
    templates, detail, code, node, draft, template, editable, generating, dirty, busy, error,
    selectNode, stageAction, archive, advise, confirmOpen, canLeave, decide, serverCopy, compareServer, useServerCopy,
  };
}
