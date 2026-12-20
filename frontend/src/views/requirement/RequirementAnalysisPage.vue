<script setup lang="ts">
/**
 * 【页面名称】需求分析
 * 【页面路径】需求分析
 * 【页面业务场景描述】选择或创建需求，编辑和下载节点文档，自动执行后续节点并处理未保存的修改和版本冲突。
 */
import { computed, ref } from "vue";
import { useRouter } from "vue-router";
import ListDetailLayout from "@/components/list-detail/ListDetailLayout.vue";
import { useWorkspaceStore } from "@/stores/workspace";
import RequirementCreateDialog from "./RequirementCreateDialog.vue";
import RequirementDocumentEditor from "./RequirementDocumentEditor.vue";
import RequirementDocumentPreview from "./RequirementDocumentPreview.vue";
import RequirementList from "./RequirementList.vue";
import RequirementStageNavigation from "./RequirementStageNavigation.vue";
import { copyDocument, exportDocument, renderDocument, renderSections } from "./requirementDocument";
import { useRequirementWorkflow } from "./useRequirementWorkflow";

const workspace = useWorkspaceStore();
const router = useRouter();
const listOpen = ref(false);
const createOpen = ref(false);
const promptOpen = ref(false);
const compareOpen = ref(false);
const adviceOpen = ref(false);
const adviceText = ref('');
const dialogTransition = { name: "dialog-fade", css: false };

const flow = useRequirementWorkflow(computed(() => createOpen.value || promptOpen.value || adviceOpen.value));
const { list, category, operator, detail, templates, code, node, template, draft, editable, generating,
  dirty, busy, error, serverCopy, confirmOpen } = flow;
const content = computed(() => renderDocument(template.value, node.value, draft.value.sections, dirty.value));
const serverContent = computed(() => {
  const remote = serverCopy.value?.nodes.find(item => item.node_code === code.value);
  return remote && template.value ? renderSections(template.value, remote.draft_sections) : "";
});

function openAdvice() {
  adviceText.value = '';
  adviceOpen.value = true;
}

async function submitAdvice() {
  if (!adviceText.value.trim()) return;
  if (await flow.advise(adviceText.value)) adviceOpen.value = false;
}

async function choose(id: number) {
  if (await flow.choose(id)) listOpen.value = false;
}

async function newRequirement() {
  if (!await flow.canLeave()) return;
  if (!workspace.companyProjects.length) {
    await router.push({ name: "project_management" });
    return;
  }
  createOpen.value = true;
}

async function compare() {
  await flow.compareServer();
  compareOpen.value = !!serverCopy.value;
}

async function useServerCopy() {
  await flow.useServerCopy();
  if (!dirty.value) compareOpen.value = false;
}
</script>

<template>
  <div class="requirement-page">
    <ListDetailLayout v-model:drawer-open="listOpen" list-title="需求列表">
      <template #list>
        <RequirementList
          v-model:expanded-groups="list.expandedGroups" v-model:prompt-open="promptOpen"
          :groups="list.groups" :search="list.search" :loading="list.loading" :selected-id="detail?.id"
          :busy="!!busy || createOpen" :generating="generating" @search="flow.setSearch" @page-change="flow.changePage"
          @create="newRequirement" @select="choose" @rename="flow.rename" @remove="flow.remove"
        />
      </template>

      <main class="workflow-main" :aria-busy="!!busy">
        <ElAlert v-if="error" type="error" :title="error" :closable="false" show-icon>
          <ElButton link type="primary" :disabled="!!busy" @click="compare">加载服务端版本以比较</ElButton>
          <ElButton link @click="copyDocument(content)">复制本地文档</ElButton>
        </ElAlert>
        <template v-if="detail">
          <RequirementStageNavigation
            :detail="detail" :templates="templates" :code="code" :busy="busy" :generating="generating"
            @select="flow.selectNode" @action="flow.stageAction" @archive="flow.archive"
          />
          <ElScrollbar class="document-scrollbar">
            <RequirementDocumentEditor
              v-if="node && template" :key="`${detail.id}-${code}`" v-model="draft.sections"
              :node="node" :template="template" :pipeline="detail.pipeline" :editable="editable"
              :busy="!!busy" :generating="generating"
              @download="exportDocument(detail, node, template.output_name, $event)"
              @advice="openAdvice"
            />
          </ElScrollbar>
        </template>
        <ElScrollbar v-else class="document-scrollbar">
          <ElEmpty :description="list.loading ? '正在加载需求…' : '选择或新建一条需求，开始文档流程'">
            <ElButton v-if="error" @click="flow.loadList(true)">重新加载</ElButton>
            <ElButton v-else type="primary" @click="newRequirement">
              {{ workspace.companyProjects.length ? '新建第一条需求' : '先配置所属项目' }}
            </ElButton>
          </ElEmpty>
        </ElScrollbar>
      </main>
    </ListDetailLayout>

    <RequirementCreateDialog
      v-model="createOpen" :category="category" :operator="operator" :create="flow.create" @created="listOpen = false"
    />
    <ElDialog v-model="adviceOpen" title="人工建议" width="min(620px, 94vw)"
      :close-on-click-modal="false" :close-on-press-escape="!busy" :show-close="!busy">
      <ElForm label-position="top" :disabled="!!busy">
        <ElFormItem :label="`对${template?.output_name || '当前文档'}的修改意见`" required>
          <ElInput v-model="adviceText" type="textarea" :rows="6" maxlength="10000" show-word-limit
            placeholder="例如：缩小实现范围，只保留主流程，并补充接口字段说明。" />
        </ElFormItem>
        <ElText type="info">将建议与当前节点全部章节（含未更新的编辑）一起发送给模型，覆盖当前文档并保留历史版本，不自动运行后续节点。</ElText>
        <ElAlert v-if="error" :title="error" type="error" :closable="false" />
      </ElForm>
      <template #footer>
        <ElButton :disabled="!!busy" @click="adviceOpen = false">取消</ElButton>
        <ElButton type="primary" :loading="busy === 'advice'" :disabled="!!busy || !adviceText.trim()"
          @click="submitAdvice">提交建议</ElButton>
      </template>
    </ElDialog>
    <ElDialog
      :transition="dialogTransition" :model-value="confirmOpen" title="是否更新文档修改？" width="min(460px, 94vw)"
      :close-on-click-modal="false" :before-close="() => flow.decide('cancel')"
    >
      当前文档有未更新的修改。更新将保存文本并自动执行后续节点，然后继续切换。
      <template #footer>
        <ElButton :disabled="!!busy" @click="flow.decide('cancel')">取消</ElButton>
        <ElButton :disabled="!!busy" @click="flow.decide('discard')">放弃修改</ElButton>
        <ElButton type="primary" :loading="!!busy" @click="flow.decide('save')">更新并继续</ElButton>
      </template>
    </ElDialog>
    <ElDialog v-model="compareOpen" title="本地文本与服务端版本" width="min(1000px, 95vw)">
      <ElAlert title="本地编辑尚未覆盖，可复制或导出后再加载服务端版本。" type="warning" :closable="false" />
      <div class="comparison form-grid">
        <div><h4>本地文本</h4><RequirementDocumentPreview :content="content" /></div>
        <div><h4>服务端版本 · 修订 {{ serverCopy?.revision }}</h4><RequirementDocumentPreview :content="serverContent" /></div>
      </div>
      <template #footer>
        <ElButton @click="copyDocument(content)">复制本地</ElButton>
        <ElButton v-if="detail && node && template" @click="exportDocument(detail, node, template.output_name, content)">导出本地</ElButton>
        <ElButton type="primary" @click="useServerCopy">加载服务端版本</ElButton>
      </template>
    </ElDialog>
  </div>
</template>

<style scoped>
.workflow-main { min-width: 0; overflow: hidden; display: flex; flex-direction: column; gap: 18px; }
.workflow-main > * { flex-shrink: 0; }
.workflow-main > .document-scrollbar { flex: 1; min-height: 0; }
.empty-stages { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; }
.empty-stages > div {
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 24px 18px;
  border: 1px solid var(--el-border-color-light);
  border-radius: 12px;
  background: var(--el-bg-color);
}
.empty-stages h3 { margin: 0; font-size: 16px; }
.empty-stages p, .empty-stages small { margin: 0; color: var(--el-text-color-secondary); font-size: 12px; line-height: 1.7; }
.empty-stages strong { color: var(--el-color-primary); font-size: 14px; }
.eyebrow { color: var(--el-text-color-secondary); letter-spacing: 1px; font-size: 11px; }
.comparison { max-height: 60vh; overflow: auto; margin-top: 20px; row-gap: 18px; }
.comparison h4 { margin: 0; }
.workbench--compact .empty-stages { grid-template-columns: 1fr; }
</style>
