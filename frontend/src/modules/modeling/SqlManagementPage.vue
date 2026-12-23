<script setup lang="ts">
/**
 * 【页面名称】SQL管理
 * 【页面路径】模型开发->SQL管理
 * 【页面业务场景描述】按当前公司和项目查找常用 SQL，直接编辑、收藏或另存到其他环境。
 */
import { computed, nextTick, ref, watch } from "vue";
import { useRouter } from "vue-router";
import { ArrowDown, EditPen, MoreFilled, Plus, Search, Star, StarFilled } from "@element-plus/icons-vue";
import "element-plus/es/components/drawer/style/css";
import { ElDrawer, ElMessage, ElMessageBox, type InputInstance } from "element-plus";
import { useCompactScreen } from "@/shared/composables/useCompactScreen";
import { useEnvironmentScope } from "@/app/composables/useEnvironmentScope";
import type { SqlAsset } from "@/modules/modeling/types";
import { SqlCodeEditor } from "@/shared/components/asyncEditors";
import { useSqlLibrary } from "./useSqlLibrary";

const router = useRouter();
const workspace = useEnvironmentScope();
const compact = useCompactScreen();
// 确认后立即移除遮罩，让连续点击切换或另存为时的下一次操作生效。
const dialogTransition = { name: "dialog-fade", css: false };
const drawer = ref(false);
const title = ref<InputInstance>();
const editor = ref<InstanceType<typeof SqlCodeEditor>>();
const list = ref<HTMLElement>();
const position = ref("第 1 行，第 1 列");
const types = { analysis: "分析", model: "模型", debug: "排查", template: "模板" };
const { loadError, loading, refresh, environments, searched, favorites, visible, hidden, draft, saved, dirty, search, starred, revision,
  error, copyError, conflict, properties, confirmOpen, copyTarget, busy, choose, decide, setEnvironment,
  save, favorite, reload, clearFilter } = useSqlLibrary();

const names = computed(() => new Map(environments.value.map((env) => [env.id, env.environment_name])));
const currentEnvironment = computed(() => names.value.get(draft.value?.environment_id ?? -1) ?? "请选择环境");
const hasEnvironment = computed(() => !!environments.value.length);
const shortDate = new Intl.DateTimeFormat("zh-CN", { month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" });
function stamp(utc: string) {
  // 后端使用 UTC 无时区时间戳。
  return shortDate.format(new Date(/(?:[+-]\d\d:\d\d|Z)$/.test(utc) ? utc : utc + "Z"));
}
function focusTitle() {
  title.value?.focus();
  title.value?.select();
}
function startCopy() {
  copyError.value = "";
  if (!draft.value) return;
  copyTarget.value = { title: (draft.value.title.trim() || "未命名 SQL").slice(0, 252) + " 副本",
    environment_id: draft.value.environment_id };
}
async function activate(row: SqlAsset | null, command?: string) {
  if (!await choose(row)) return;
  drawer.value = false;
  await nextTick();
  if (command === "copy") startCopy();
  else if (!row || command === "rename") focusTitle();
}
async function copyText(full = false) {
  const selected = !full && editor.value?.selection();
  const text = selected || draft.value?.content;
  if (!text) return;
  try {
    await navigator.clipboard.writeText(text);
    ElMessage.success(selected ? "已复制选中内容" : "已复制全文");
  } catch {
    ElMessage.warning("浏览器未允许剪贴板访问，请在编辑器中手动复制。");
  }
}
async function confirmReload() {
  try {
    await ElMessageBox.confirm("重新加载会放弃当前修改，建议先复制或另存为。", "重新加载 SQL", {
      confirmButtonText: "放弃修改并加载", cancelButtonText: "取消", type: "warning",
    });
  } catch { return; }
  await reload();
}
async function reveal() {
  clearFilter();
  if (compact.value) drawer.value = true;
  await nextTick();
  list.value?.querySelector(".selected")?.scrollIntoView({ block: "nearest" });
}
watch(compact, () => { drawer.value = false; });
watch(() => [search.value, starred.value], () => list.value?.scrollTo(0, 0));
watch(() => saved.value?.updated_at, async () => {
  await nextTick();
  if (!compact.value && !hidden.value) list.value?.querySelector(".selected")?.scrollIntoView({ block: "nearest" });
});
</script>

<template>
  <ElSkeleton v-if="(workspace.loading || loading) && !draft" :rows="8" animated />
  <div v-else class="sql-library workspace-fill">
    <component :is="compact ? ElDrawer : 'aside'"
      v-bind="compact ? { modelValue: drawer, direction: 'ltr', size: 'min(88vw, 330px)', title: 'SQL 列表', appendToBody: true } : {}"
      @update:model-value="drawer = $event">
      <div class="library-panel">
        <div class="list-bar">
          <strong>我的 SQL</strong>
          <ElButton type="primary" :icon="Plus" :disabled="!hasEnvironment || !!busy" @click="activate(null)">新建 SQL</ElButton>
        </div>
        <ElInput v-model="search" :prefix-icon="Search" clearable placeholder="搜索标题或 SQL 正文" aria-label="搜索 SQL" />
        <div class="filters">
          <button :aria-pressed="!starred" @click="starred = false">全部 {{ searched.length }}</button>
          <button :aria-pressed="starred" @click="starred = true">已收藏 {{ favorites.length }}</button>
        </div>
        <div ref="list" class="records">
          <div v-if="draft && !saved" class="record selected new">
            <strong class="truncate">{{ draft.title || "未命名 SQL" }}</strong>
            <span class="dot" v-if="dirty" />
          </div>
          <div v-for="item in visible" :key="item.id" class="record" :class="{ selected: item.id === saved?.id }" @click.self="activate(item)">
            <button class="star" :class="{ filled: item.is_favorite }" :disabled="!!busy"
              :aria-label="(item.is_favorite ? '取消收藏 ' : '收藏 ') + item.title"
              :aria-pressed="item.is_favorite" @click="favorite(item)">
              <ElIcon :size="20"><StarFilled v-if="item.is_favorite" /><Star v-else /></ElIcon>
            </button>
            <button class="record-body" :aria-current="item.id === saved?.id" @click="activate(item)">
              <span class="record-title"><strong class="truncate" :title="item.title">{{ item.title }}</strong>
                <span v-if="dirty && saved?.id === item.id" class="dot" /></span>
              <span class="details"><span class="truncate">{{ names.get(item.environment_id) }}</span>
                <time>{{ stamp(item.updated_at) }}</time></span>
            </button>
            <ElDropdown trigger="click" @command="(command: string) => activate(item, command)">
              <button class="more" :aria-label="'更多操作 ' + item.title"><ElIcon><MoreFilled /></ElIcon></button>
              <template #dropdown><ElDropdownMenu>
                <ElDropdownItem command="rename">重命名</ElDropdownItem>
                <ElDropdownItem command="copy">另存为</ElDropdownItem>
              </ElDropdownMenu></template>
            </ElDropdown>
          </div>
          <div v-if="!visible.length && (saved || !draft || search || starred)" class="no-results">
            <p>{{ search ? "没有匹配的 SQL" : starred ? "还没有收藏的 SQL" : "还没有保存的 SQL" }}</p>
            <ElButton v-if="search || starred" link type="primary" @click="clearFilter">清空筛选</ElButton>
          </div>
        </div>
      </div>
    </component>

    <main class="edit-pane">
      <div v-if="compact" class="mobile-bar">
        <ElButton @click="drawer = true">SQL 列表</ElButton>
        <ElButton :disabled="!hasEnvironment || !!busy" type="primary" :icon="Plus" @click="activate(null)">新建 SQL</ElButton>
      </div>
      <ElEmpty v-if="(workspace.error || loadError) && !draft" description="SQL 加载失败">
        <ElButton @click="workspace.error ? workspace.loadScope() : refresh()">重新加载</ElButton>
      </ElEmpty>
      <ElEmpty v-else-if="!hasEnvironment" description="请先配置工作环境">
        <ElButton type="primary" @click="router.push({ name: 'routing' })">进入环境管理</ElButton>
      </ElEmpty>
      <ElEmpty v-else-if="!draft" description="还没有保存的 SQL">
        <ElButton type="primary" :icon="Plus" @click="activate(null)">新建第一条 SQL</ElButton>
      </ElEmpty>
      <template v-else>
        <div class="editor-top">
          <div class="command-bar">
            <div class="title">
              <ElInput ref="title" v-model="draft.title" aria-label="SQL 标题" placeholder="未命名 SQL" maxlength="256"
                @keydown.enter.prevent="editor?.focus()" />
              <ElButton link :icon="EditPen" aria-label="重命名" @click="focusTitle" />
            </div>
            <span class="state" :class="{ pending: dirty }">
              <span v-if="dirty" class="dot" />{{ busy === "save" ? "保存中" : dirty ? "未保存" : saved ? "已保存" : "新建" }}
            </span>
            <div class="actions">
              <ElButton :disabled="!draft.content" @click="copyText()">复制</ElButton>
              <ElButton :disabled="!!busy || !draft.content.trim()" @click="startCopy">另存为</ElButton>
              <ElButton type="primary" :loading="busy === 'save'" :disabled="!!busy || (!!saved && !dirty)" @click="save()">保存</ElButton>
            </div>
          </div>
          <div class="details">
            <strong class="truncate">{{ currentEnvironment }}</strong>
            <span v-if="draft.dialect" class="dialect">{{ draft.dialect }}</span>
            <span class="truncate summary">{{ draft.summary }}</span>
            <ElButton type="primary" link :aria-expanded="properties" @click="properties = !properties">
              属性<ElIcon :class="{ flipped: properties }"><ArrowDown /></ElIcon>
            </ElButton>
          </div>
          <ElForm v-if="properties" class="props" label-position="top" @submit.prevent>
            <ElFormItem label="所属环境">
              <ElSelect :model-value="draft.environment_id" placeholder="选择环境" :disabled="!!saved || !!busy" @update:model-value="setEnvironment">
                <ElOption v-for="env in environments" :key="env.id" :label="env.environment_name" :value="env.id" />
              </ElSelect>
            </ElFormItem>
            <ElFormItem label="SQL 类型">
              <ElSelect v-model="draft.sql_type">
                <ElOption v-for="(name, value) in types" :key="value" :label="name" :value="value" />
              </ElSelect>
            </ElFormItem>
            <ElFormItem label="方言"><ElInput v-model="draft.dialect" maxlength="32" placeholder="如 Hive" /></ElFormItem>
            <ElFormItem label="用途说明"><ElInput v-model="draft.summary" placeholder="选填" /></ElFormItem>
          </ElForm>
          <div v-if="hidden" class="notice">当前 SQL 未在筛选结果中 <ElButton link type="primary" @click="reveal">显示当前项</ElButton></div>
          <div v-if="error && !copyTarget" class="notice warning" role="alert">{{ error }}
            <ElButton v-if="conflict" link type="primary" @click="confirmReload">重新加载</ElButton>
            <ElButton v-else link type="primary" :disabled="!!busy" @click="save()">重试</ElButton>
            <ElButton link type="primary" :disabled="!draft.content" @click="copyText(true)">复制全文</ElButton>
          </div>
        </div>
        <SqlCodeEditor :key="revision" ref="editor" v-model="draft.content" :dialect="draft.dialect"
          @cursor="(line, column) => position = '第 ' + line + ' 行，第 ' + column + ' 列'" />
        <footer>
          <span>{{ saved ? "上次保存 " + stamp(saved.updated_at) : "尚未保存" }}</span>
          <span>{{ position }}</span>
          <span v-if="!compact">⌘ S / Ctrl + S 保存</span>
        </footer>
      </template>
    </main>

    <ElDialog :model-value="confirmOpen" title="是否保存修改？" width="min(440px, 94vw)" append-to-body :transition="dialogTransition"
      :close-on-click-modal="false" :before-close="() => decide('cancel')">
      <span class="prompt">“{{ draft?.title || "未命名 SQL" }}”有未保存的修改。</span>
      <template #footer>
        <div class="buttons">
          <ElButton :disabled="!!busy" @click="decide('cancel')">取消</ElButton>
          <ElButton :disabled="!!busy" @click="decide('discard')">放弃修改</ElButton>
          <ElButton type="primary" :loading="!!busy" @click="decide('save')">保存并继续</ElButton>
        </div>
      </template>
    </ElDialog>
    <ElDialog :model-value="!!copyTarget" title="另存为" width="min(420px, 94vw)" append-to-body :transition="dialogTransition"
      :close-on-click-modal="false" :show-close="!busy" :close-on-press-escape="!busy"
      :before-close="() => { if (!busy) copyTarget = null; }">
      <ElForm v-if="copyTarget" label-position="top" @submit.prevent="save(true)">
        <ElFormItem label="副本标题"><ElInput v-model="copyTarget.title" maxlength="256" /></ElFormItem>
        <ElFormItem label="目标环境"><ElSelect v-model="copyTarget.environment_id" placeholder="选择环境">
          <ElOption v-for="env in environments" :key="env.id" :label="env.environment_name" :value="env.id" />
        </ElSelect></ElFormItem>
        <ElAlert v-if="copyError" type="warning" :title="copyError" :closable="false" />
      </ElForm>
      <template #footer>
        <ElButton :disabled="!!busy" @click="copyTarget = null">取消</ElButton>
        <ElButton type="primary" :loading="!!busy" @click="save(true)">保存副本</ElButton>
      </template>
    </ElDialog>
  </div>
</template>

<style scoped>
.sql-library {
  display: grid;
  grid-template-columns: clamp(242px, 22vw, 314px) minmax(0, 1fr);
  gap: 14px;
  min-height: 470px;
  grid-template-rows: minmax(0, 1fr);
  min-width: 0;
}
aside { min-height: 0; }
.library-panel, .edit-pane {
  display: flex;
  flex-direction: column;
  box-sizing: border-box;
  height: 100%;
  min-width: 0;
  overflow: hidden;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-light);
  border-radius: 12px;
  box-shadow: 0 4px 16px rgb(52 87 37 / 5%);
}
.library-panel { padding: 18px 15px 10px; }
.list-bar, .details, .command-bar, footer, .mobile-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.list-bar { margin-bottom: 16px; font-size: 17px; }
.library-panel button:not(.el-button) {
  padding: 0;
  background: none;
  font: inherit;
  color: inherit;
  border: none;
  cursor: pointer;
}
.filters { margin: 8px 0; display: flex; gap: 26px; border-bottom: 1px solid var(--el-border-color-light); font-size: 14px; }
.filters button[aria-pressed] { height: 42px; color: #66766f; border-bottom: 2px solid transparent; }
.filters button[aria-pressed=true] { font-weight: 600; color: var(--el-color-primary); border-color: currentColor; }
.records { flex: 1; overflow: auto; margin-inline: -7px; }
.record { cursor: pointer; display: flex; align-items: baseline; padding: 12px 8px; gap: 7px; margin-bottom: 4px; border-radius: 7px; }
.record.new { cursor: default; align-items: center; font-size: 14px; }
.record:hover { background: var(--el-bg-color-page); }
.record.selected { background: var(--el-color-primary-light-9); box-shadow: inset 3px 0 var(--el-color-primary); color: var(--el-color-primary-dark-2); }
.record .star, .record .more { align-self: flex-start; line-height: 1; color: #839385; }
.record .more { width: 20px; height: 20px; }
.record .star.filled { color: #d9921b; }
.record-body { text-align: left; flex: 1; min-width: 0; }
.record-title { display: flex; gap: 7px; align-items: center; font-size: 15px; }
.truncate { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.dot { flex: none; border-radius: 50%; width: 8px; height: 8px; background: #ca7626; }
.details, footer, .state, .no-results { color: #65766b; font-size: 14px; }
.details strong { color: #314536; }
.record .details { margin-top: 7px; font-size: 12px; gap: 4px; margin-right: -21px; }
time, .dialect, .state { flex: none; }
.no-results { margin: 34px auto; text-align: center; }
.edit-pane > .el-empty { margin: auto; }
.editor-top { padding: 18px 22px 14px; border-bottom: 1px solid var(--el-border-color-light); }
.command-bar { margin-bottom: 14px; flex-wrap: wrap; }
.title { display: flex; align-items: center; flex: 1; min-width: 130px; max-width: 100%; }
.title :deep(.el-input__wrapper) { padding: 0 4px; box-shadow: none; }
.title :deep(.el-input__inner) { color: #23372c; font-size: 20px; font-weight: 600; }
.title :deep(.el-input__wrapper.is-focus) { box-shadow: 0 0 0 1px var(--el-color-primary) inset; }
.state { display: flex; gap: 7px; align-items: center; font-size: 13px; }
.state.pending { color: #a55f17; }
.summary { flex: 1; min-width: 0; }
.dialect { border-left: var(--el-border); padding-left: 14px; }
.flipped { transform: rotate(180deg); }
.props { display: grid; grid-template-columns: 1.2fr 1fr 1fr 1.5fr; gap: 10px; margin-top: 12px; }
.props :deep(.el-form-item) { margin-bottom: 0; min-width: 0; }
.edit-pane :deep(.code-area) { height: auto; flex: 1; }
footer { padding: 14px 20px; border-top: 1px solid var(--el-border-color-light); font-size: 12px; flex-wrap: wrap; }
footer span:first-child { margin-right: auto; }
.notice { margin-top: 10px; font-size: 13px; color: var(--el-text-color-secondary); }
.warning { color: var(--el-color-danger); }
.buttons { display: flex; justify-content: flex-end; gap: 6px; flex-wrap: wrap; }
.buttons :deep(.el-button) { margin: 0; }
.prompt { overflow-wrap: anywhere; }
.mobile-bar { padding: 12px; }
@container (max-width: 540px) {
  .props { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
.edit-pane { container-type: inline-size; }
.workbench--compact .sql-library { grid-template-columns: minmax(0, 1fr); min-height: 620px; }
.workbench--compact .editor-top { padding: 6px 12px 12px; }
.workbench--compact .title :deep(.el-input__inner) { font-size: 16px; }
.workbench--compact .actions { width: 100%; display: flex; }
.workbench--compact .actions .el-button { flex: 1; padding-inline: 7px; margin-left: 5px; }
.workbench--compact .details { gap: 6px; }
.workbench--compact .dialect { padding-left: 6px; }
.workbench--compact footer { padding: 10px; }
</style>
