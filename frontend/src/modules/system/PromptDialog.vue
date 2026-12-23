<script setup lang="ts">
/**
 * 【页面名称】提示词管理
 * 【页面路径】系统设置->提示词管理 /settings/prompts
 * 【页面业务场景描述】新增或编辑提示词，按一级节点加载二级分类，校验并保存正文。
 */
import { useLatestRequest } from "@/shared/composables/useLatestRequest";
import { useDialogForm } from "@/shared/composables/useDialogForm";
import ManagementDialog from "@/shared/components/entity/ManagementDialog.vue";
import { computed, onMounted, reactive, ref } from "vue";
import type { FormRules } from "element-plus";
import { promptApi, promptFieldErrors, type PromptCategory, type PromptInput, type PromptRecord } from "@/modules/system/api/prompt";

const props = defineProps<{ row?: PromptRecord }>();
const emit = defineEmits<{ saved: []; close: [] }>();
const fields = reactive<PromptInput>({
  catL1Id: props.row?.catL1Id ?? "",
  catL2Id: props.row?.catL2Id ?? "",
  content: props.row?.content ?? "",
});
const first = ref<PromptCategory[]>([]);
const second = ref<PromptCategory[]>([]);
const loading = ref<1 | 2>();
const categoryError = ref(false);
const unavailable = computed(() => !loading.value && !categoryError.value &&
  (!first.value.length || (!!fields.catL1Id && !second.value.length)));
const saveError = ref(false);
const errors = ref<Partial<Record<keyof PromptInput, string>>>({});
const maxLength = 5000;
const length = computed(() => Array.from(fields.content.trim()).length);
const rules: FormRules<PromptInput> = {
  catL1Id: [{ required: true, message: "请选择一级分类", trigger: "change" }],
  catL2Id: [{ required: true, message: "请选择二级分类", trigger: "change" }],
  content: [{
    required: true, trigger: "blur",
    validator: (_, value: string, done) => {
      if (!value) return done(new Error("请填写提示词内容"));
      if (!length.value) return done(new Error("提示词内容不能为空"));
      if (length.value > maxLength) return done(new Error("提示词内容超过 5000 字符"));
      done();
    },
  }],
};

const categories = useLatestRequest();
async function loadCategories(reloadFirst = true) {
  const signal = categories.start();
  categoryError.value = false;
  second.value = [];
  try {
    if (reloadFirst) {
      loading.value = 1;
      const options = await promptApi.categories(undefined, signal);
      if (signal.aborted) return;
      first.value = options;
      if (!options.some(option => option.id === fields.catL1Id)) {
        fields.catL1Id = "";
        fields.catL2Id = "";
        return;
      }
    }
    loading.value = 2;
    const options = await promptApi.categories(fields.catL1Id, signal);
    // 快速切换一级分类时只接受最后一次请求的选项。
    if (signal.aborted) return;
    second.value = options;
    if (!options.some(option => option.id === fields.catL2Id)) fields.catL2Id = "";
  } catch {
    if (!signal.aborted) categoryError.value = true;
  } finally {
    if (!signal.aborted) loading.value = undefined;
  }
}

function changeFirst() {
  fields.catL2Id = "";
  errors.value.catL1Id = errors.value.catL2Id = undefined;
  form.value?.clearValidate("catL2Id");
  void loadCategories(false);
}

const { visible, saving: submitting, form, submit } = useDialogForm({
  blocked: () => !!loading.value || unavailable.value || categoryError.value,
  prepare() {
    saveError.value = false;
    errors.value = {};
  },
  async save() {
    const body = { ...fields, content: fields.content.trim() };
    if (props.row) await promptApi.update(props.row.id, body);
    else await promptApi.create(body);
  },
  saved: () => emit("saved"),
  failed(error) {
    errors.value = promptFieldErrors(error);
    saveError.value = !errors.value.catL1Id && !errors.value.catL2Id && !errors.value.content;
  },
});

onMounted(() => loadCategories());
</script>

<template>
  <ManagementDialog v-model="visible" :saving="submitting" :title="row ? '编辑提示词' : '新增提示词'" width="min(660px, 94vw)" top="7vh"
    @closed="emit('close')">
    <div class="stack">
      <ElAlert v-if="categoryError || unavailable" :type="categoryError ? 'error' : 'warning'" show-icon :closable="false"
        :title="categoryError ? '分类加载失败，请刷新重试' : '暂无可用分类'">
        <ElButton type="primary" link @click="loadCategories()">重新加载</ElButton>
      </ElAlert>
      <ElAlert v-if="saveError" type="error" title="保存失败，请重试" show-icon :closable="false" />
      <ElForm ref="form" class="form-grid" :model="fields" :rules="rules" label-position="top"
        :disabled="submitting" @submit.prevent="submit">
        <ElFormItem v-if="row" label="提示词编号" class="full-width">
          <ElInput :model-value="row.id" readonly />
        </ElFormItem>
        <ElFormItem label="一级分类" prop="catL1Id" :error="errors.catL1Id">
          <ElSelect v-model="fields.catL1Id" placeholder="请选择一级分类" no-data-text="暂无可用分类"
            :loading="loading === 1" :disabled="categoryError || loading === 1" @change="changeFirst">
            <ElOption v-for="item in first" :key="item.id" :value="item.id" :label="item.name" />
          </ElSelect>
        </ElFormItem>
        <ElFormItem label="二级分类" prop="catL2Id" :error="errors.catL2Id">
          <ElSelect v-model="fields.catL2Id" placeholder="请选择二级分类" no-data-text="暂无可用分类"
            :disabled="categoryError || !!loading || !fields.catL1Id" :loading="loading === 2"
            @change="errors.catL2Id = undefined">
            <ElOption v-for="item in second" :key="item.id" :value="item.id" :label="item.name" />
          </ElSelect>
        </ElFormItem>
        <ElFormItem class="full-width" label="提示词内容" prop="content" :error="errors.content">
          <ElInput v-model="fields.content" type="textarea" :rows="9" placeholder="请输入提示词内容"
            @input="errors.content = undefined" />
          <ElText size="small" :type="length > maxLength ? 'danger' : 'info'">{{ length }} / {{ maxLength }}</ElText>
        </ElFormItem>
      </ElForm>
    </div>
    <template #footer>
      <ElButton :disabled="submitting" @click="visible = false">取消</ElButton>
      <ElButton type="primary" :loading="submitting" :disabled="!!loading || categoryError || unavailable"
        @click="submit">保存</ElButton>
    </template>
  </ManagementDialog>
</template>
