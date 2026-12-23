<script setup lang="ts">
/**
 * 【页面名称】模型配置弹窗
 * 【页面路径】系统设置->模型管理 /settings/llm-models
 * 【页面业务场景描述】新增或编辑模型配置。只允许查看本次填写的密钥，更换服务地址时必须重新输入。
 */
import { computed, onScopeDispose, reactive, ref, watch } from "vue";
import type { FormRules } from "element-plus";
import ManagementDialog from "@/shared/components/entity/ManagementDialog.vue";
import { useDialogForm } from "@/shared/composables/useDialogForm";
import { modelApi, modelError, type ModelInput, type ModelRecord } from "./api/model";

const props = defineProps<{ row?: ModelRecord }>();
const emit = defineEmits<{ saved: [connectionChanged: boolean]; close: [] }>();
const fields = reactive({
  model_name: props.row?.model_name ?? "",
  base_url: props.row?.base_url ?? "",
  api_key: "",
  provider: props.row?.provider ?? "",
  remark: props.row?.remark ?? "",
});
const saveError = ref("");
const normalizeUrl = (value: string) => value.trim().replace(/\/+$/, "");
const baseUrl = computed(() => normalizeUrl(fields.base_url));
const addressChanged = computed(() => !!props.row && baseUrl.value !== normalizeUrl(props.row.base_url));
const keyRequired = computed(() => !props.row || addressChanged.value);
const connectionChanged = computed(() => addressChanged.value || !!fields.api_key.trim() ||
  fields.model_name.trim() !== props.row?.model_name);

function addressError(value: string) {
  if (!value) return "请填写模型 Base URL";
  if (!/^https:\/\/[^/]/i.test(value) || /[\s\\?#@]/.test(value)) {
    return "请填写不含账号、查询参数和片段的 HTTPS 地址";
  }
  try {
    const url = new URL(value);
    if (url.port === "0" || /(^|\.)localhost\.?$/i.test(url.hostname)) return "请填写可访问的公网 HTTPS 地址";
    if (/\/chat\/completions$/i.test(url.pathname)) return "请输入服务根地址，去掉末尾的 /chat/completions";
  } catch {
    return "请填写有效的 HTTPS 服务地址";
  }
}

const rules = computed<FormRules<typeof fields>>(() => ({
  model_name: [{ required: true, whitespace: true, message: "请填写模型名称", trigger: "blur" }],
  base_url: [{
    required: true, trigger: "blur",
    validator: (_rule, _value, done) => {
      const message = addressError(baseUrl.value);
      done(message ? new Error(message) : undefined);
    },
  }],
  api_key: [{
    required: keyRequired.value, trigger: "blur",
    validator: (_rule, value: string, done) => {
      const key = value.trim();
      if (!key && keyRequired.value) {
        return done(new Error(addressChanged.value ? "修改服务地址后，请重新填写 API Key" : "请填写模型 API Key"));
      }
      if (key && !/^[!-~]{1,8192}$/.test(key)) return done(new Error("API Key 格式无效，请检查空格和特殊字符"));
      done();
    },
  }],
  provider: [{ required: true, whitespace: true, message: "请填写模型厂商", trigger: "blur" }],
}));

const { visible, saving, form, submit } = useDialogForm({
  prepare: () => { saveError.value = ""; },
  async save() {
    const key = fields.api_key.trim();
    const body: ModelInput = {
      model_name: fields.model_name.trim(), base_url: baseUrl.value, provider: fields.provider.trim(),
      remark: fields.remark.trim(), ...(key ? { api_key: key } : {}),
    };
    if (props.row) await modelApi.update(props.row.id, body);
    else await modelApi.create(body);
  },
  saved: () => emit("saved", connectionChanged.value),
  failed: cause => { saveError.value = modelError(cause, "保存模型配置失败，请重试", fields.api_key.trim()); },
});
watch(keyRequired, () => form.value?.clearValidate("api_key"));
onScopeDispose(() => { fields.api_key = ""; });
</script>

<template>
  <ManagementDialog v-model="visible" :title="row ? '编辑模型' : '新增模型'" :saving="saving"
    width="min(540px, 94vw)" top="6vh" @closed="emit('close')">
    <ElForm ref="form" :model="fields" :rules="rules" :disabled="saving" :validate-on-rule-change="false"
      label-position="top" @submit.prevent="submit">
      <ElFormItem label="模型名称" prop="model_name">
        <ElInput v-model="fields.model_name" maxlength="128" placeholder="请输入厂商提供的模型 ID" />
      </ElFormItem>
      <ElFormItem label="模型 Base URL" prop="base_url">
        <ElInput v-model="fields.base_url" maxlength="512" placeholder="例如 https://api.example.com/v1" />
      </ElFormItem>
      <ElFormItem label="模型 API Key" prop="api_key">
        <ElInput v-model="fields.api_key" type="password" show-password autocomplete="new-password"
          :placeholder="addressChanged ? '服务地址已更改，请重新输入密钥' : row ? '留空保留原密钥' : '请输入 API Key'" />
      </ElFormItem>
      <ElFormItem label="模型厂商" prop="provider">
        <ElInput v-model="fields.provider" maxlength="128" placeholder="请输入模型厂商" />
      </ElFormItem>
      <ElFormItem label="备注" prop="remark">
        <ElInput v-model="fields.remark" type="textarea" :rows="3" maxlength="500" show-word-limit
          placeholder="可填写模型用途等信息" />
      </ElFormItem>
      <ElText v-if="row && connectionChanged" type="info" size="small">保存后，模型状态将恢复为「未测试」。</ElText>
      <ElAlert v-if="saveError" :title="saveError" type="error" show-icon :closable="false" />
    </ElForm>
    <template #footer>
      <ElButton :disabled="saving" @click="visible = false">取消</ElButton>
      <ElButton type="primary" :loading="saving" @click="submit">保存模型配置</ElButton>
    </template>
  </ManagementDialog>
</template>
