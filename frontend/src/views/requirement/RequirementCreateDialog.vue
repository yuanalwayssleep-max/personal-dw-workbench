<script setup lang="ts">
/**
 * 【页面名称】需求分析
 * 【页面路径】需求分析
 * 【页面业务场景描述】填写需求名称、选择所属项目和需求分类，可补充提示词、负责人、背景与期望完成日期。
 */
import { ref, watch } from "vue";
import type { FormInstance, FormRules } from "element-plus";
import { Briefcase, Cpu, DataAnalysis } from "@element-plus/icons-vue";
import { useWorkspaceStore } from "@/stores/workspace";
import type { RequirementCategory, RequirementCreate } from "@/types/requirement";
import { requirementCategories } from "./useRequirementList";
import { newKey } from "./useRequirementWorkflow";

const props = defineProps<{
  category: RequirementCategory;
  operator: string;
  create: (input: RequirementCreate) => Promise<void>;
}>();
const open = defineModel<boolean>({ required: true });
const emit = defineEmits<{ created: [] }>();
const workspace = useWorkspaceStore();
const busy = ref(false);
const error = ref("");
const form = ref<RequirementCreate>();
const formRef = ref<FormInstance>();
const rules: FormRules<RequirementCreate> = {
  title: { required: true, whitespace: true, message: "请填写需求名称", trigger: "blur" },
  project_id: { required: true, message: "请选择所属项目", trigger: "change" },
};
const categoryIcons = { business: Briefcase, data: DataAnalysis, technical: Cpu };
const categoryOptions = requirementCategories.map(({ code, label }) => ({
  value: code, label, icon: categoryIcons[code],
}));

watch(open, visible => {
  if (!visible) return;
  error.value = "";
  form.value = {
    title: "",
    category: props.category,
    company_name: workspace.activeCompanyName,
    project_id: workspace.activeProjectId ?? "",
    owner: props.operator,
    background: "",
    idea: "",
    due_date: null,
    idempotency_key: newKey(),
  };
});

async function submit() {
  if (!form.value || !formRef.value || busy.value) return;
  busy.value = true;
  error.value = "";
  try {
    if (!await formRef.value.validate().catch(() => false)) return;
    await props.create({ ...form.value });
    open.value = false;
    emit("created");
  } catch (e) {
    error.value = e instanceof Error ? e.message : "创建失败";
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <ElDialog
    v-model="open" title="新建需求" width="min(680px, 94vw)" destroy-on-close
    :close-on-click-modal="false" :close-on-press-escape="!busy" :show-close="!busy"
  >
    <ElForm v-if="form" ref="formRef" :model="form" :rules="rules" label-position="top" :disabled="busy" @submit.prevent="submit">
      <div class="form-grid">
        <ElFormItem label="需求名称" prop="title">
          <ElInput v-model="form.title" maxlength="200" placeholder="例如：订单日报增加支付渠道分析" />
        </ElFormItem>
        <ElFormItem label="所属项目" prop="project_id">
          <ElSelect v-model="form.project_id" placeholder="请选择所属项目" clearable filterable>
            <ElOption v-for="project in workspace.companyProjects" :key="project.id" :value="project.id" :label="project.name" />
          </ElSelect>
        </ElFormItem>
      </div>
      <ElFormItem label="需求分类">
        <ElSegmented v-model="form.category" :options="categoryOptions" block class="category-picker" aria-label="需求分类">
          <template #default="{ item }">
            <span class="category-label">
              <ElIcon :size="18" aria-hidden="true"><component :is="item.icon" /></ElIcon>
              {{ item.label }}
            </span>
          </template>
        </ElSegmented>
      </ElFormItem>
      <ElFormItem label="需求想法（提示词）">
        <ElInput
          v-model="form.idea" type="textarea" :rows="6" maxlength="100000"
          placeholder="选填，描述需求目标、业务场景和期望结果"
        />
      </ElFormItem>
      <p class="muted">填写提示词后创建，将自动执行产品设计、技术方案和验收标准设计。留空可在创建后补充，点击“更新”再启动。</p>
      <ElCollapse class="optional-details">
        <ElCollapseItem title="补充信息（选填）" name="optional">
          <div class="form-grid">
            <ElFormItem label="负责人">
              <ElInput v-model="form.owner" maxlength="100" placeholder="选填，默认需求发起人" />
            </ElFormItem>
            <ElFormItem label="期望文档完成日期">
              <ElDatePicker v-model="form.due_date" type="date" value-format="YYYY-MM-DD" placeholder="选填" />
            </ElFormItem>
          </div>
          <ElFormItem label="业务背景">
            <ElInput v-model="form.background" type="textarea" :rows="3" maxlength="50000" placeholder="选填：现状或业务背景" />
          </ElFormItem>
        </ElCollapseItem>
      </ElCollapse>
      <ElAlert v-if="busy" title="正在创建需求，请稍候…" type="info" :closable="false" />
      <ElAlert v-if="error" :title="error" type="error" :closable="false" />
    </ElForm>
    <template #footer>
      <ElButton :disabled="busy" @click="open = false">取消</ElButton>
      <ElButton type="primary" :loading="busy" @click="submit">创建需求</ElButton>
    </template>
  </ElDialog>
</template>

<style scoped>
.category-picker {
  --el-border-radius-base: 10px;
  --el-segmented-padding: 4px;
  --el-segmented-item-selected-bg-color: var(--el-color-primary-light-9);
  --el-segmented-item-selected-color: var(--el-color-primary-dark-2);
  --el-segmented-item-hover-bg-color: var(--el-bg-color);
  width: 100%;
  min-height: 48px;
}
.category-picker :deep(.el-segmented__item-selected) { box-shadow: inset 0 0 0 1px var(--el-color-primary-light-5); }
.category-picker :deep(.el-segmented__item-selected.is-focus-visible::before) { outline-color: var(--el-color-primary); }
.category-picker :deep(.is-selected) { font-weight: 600; }
.category-label { display: flex; align-items: center; justify-content: center; gap: 8px; }
.workbench--compact .category-label { flex-direction: column; gap: 4px; padding: 8px 0; }
.muted { margin: 0; color: var(--el-text-color-secondary); font-size: 12px; }
.optional-details { margin: 18px 0; }
.optional-details :deep(.el-date-editor) { width: 100%; }
</style>
