<script setup lang="ts">
/**
 * 【页面名称】服务器管理
 * 【页面路径】环境管理->服务器管理
 * 【页面业务场景描述】新增和编辑执行服务器，校验连接信息并测试 SSH 登录。
 */
import { computed, onBeforeUnmount, reactive, ref, watch } from "vue";
import { ElMessage, type FormInstance, type FormRules } from "element-plus";
import { cloudProviders, resourceError, servers, type ExecutionServer } from "@/modules/environment/api/servers";
import ServerCredentialInput from "./ServerCredentialInput.vue";
import { useServerConnectionTest } from "./useServerConnectionTest";

const props = defineProps<{
  row?: ExecutionServer;
  rows: ExecutionServer[];
  partialList: boolean;
}>();
const emit = defineEmits<{ close: []; saved: [] }>();
const server = props.row;
const form = ref<FormInstance>();
const visible = ref(true);
const submitting = ref(false);
const message = ref("");
const errors = ref<Record<string, string>>({});
const fields = reactive({
  name: props.row?.name ?? "", remark: props.row?.remark ?? "", status: props.row?.status ?? 1,
  cloudProvider: server?.cloudProvider ?? undefined,
  host: server?.host ?? "", port: server?.port ?? 22, account: server?.account ?? "", credential: "",
});
const loadingCredential = ref(false);
const credentialInput = ref<InstanceType<typeof ServerCredentialInput>>();
const { isTesting, testConnection, clearTests } = useServerConnectionTest();
const testing = computed(() => isTesting());

for (const key of Object.keys(fields) as (keyof typeof fields)[]) {
  watch(() => fields[key], () => { delete errors.value[key]; });
}

const rules: FormRules = {
  name: [
    { required: true, whitespace: true, message: "请输入服务器名称" },
    { validator: (_, value: string) => !props.rows.some(item => item.id !== props.row?.id && item.name === value.trim()),
      message: "名称已存在", trigger: "blur" },
  ],
  host: [{ required: true, whitespace: true, message: "请输入主机地址" }],
  port: [{ type: "integer", required: true, min: 1, max: 65535, message: "请输入 1 到 65535 之间的端口" }],
};

function testServer() {
  if (submitting.value || loadingCredential.value || testing.value) return;
  const host = fields.host.trim();
  const port = fields.port ?? 22;
  const username = fields.account.trim();
  const password = credentialInput.value?.getTestPassword() ?? "";
  // 按 ID 测试会使用整条已保存配置，不能忽略表单中改过的地址、端口或账号。
  const useSaved = server?.hasCredential && !fields.credential.trim()
    && host === server.host && port === server.port && username === server.account;

  // 只检查连接信息。保存时账号、密钥仍可选，端口仍必填。
  const issues: Record<string, string> = {};
  if (!host) issues.host = "请填写主机地址";
  if (!Number.isInteger(port) || port < 1 || port > 65535) issues.port = "端口格式不正确";
  if (!username) issues.account = "请填写连接账号";
  if (!useSaved && !password.trim()) issues.credential = "请填写密码";
  else if (/[\r\n]|^\s*(-----BEGIN .*PRIVATE KEY-----|PuTTY-User-Key-File-)/.test(password)) {
    issues.credential = "仅支持密码认证，请填写连接密码";
  }
  const connectionFields = ["host", "port", "account", "credential"];
  for (const key of connectionFields) errors.value[key] = issues[key] ?? "";
  if (Object.keys(issues).length) return;
  form.value?.clearValidate(connectionFields);
  void testConnection(useSaved ? server.id : { host, port, username, password });
}

async function saveServer() {
  const body = {
    name: fields.name.trim(), cloudProvider: fields.cloudProvider ?? null, host: fields.host.trim(), port: fields.port,
    account: fields.account.trim(), remark: fields.remark.trim(),
    credential: fields.credential.trim() ? fields.credential : undefined,
  };
  return server ? servers.update(server.id, body) : servers.create({ ...body, status: fields.status });
}

async function submit() {
  if (!form.value || submitting.value || testing.value || loadingCredential.value) return;
  submitting.value = true;
  message.value = "";
  errors.value = {};
  try {
    if (!await form.value.validate().catch(() => false)) return;
    const name = fields.name.trim();
    if (props.partialList && name !== props.row?.name) {
      const { items } = await servers.list({ keyword: name }, 1, 100);
      if (items.some(item => item.name === name)) {
        errors.value.name = "名称已存在";
        return;
      }
      if (!visible.value) return;
    }
    await saveServer();
    ElMessage.success(server ? "服务器已更新" : "服务器已新增");
    emit("saved");
  } catch (error) {
    const result = resourceError(error, "保存失败，请重试");
    errors.value = result.fields;
    if (!Object.keys(result.fields).some(key => key in fields)) message.value = result.message;
  } finally {
    submitting.value = false;
  }
}

onBeforeUnmount(() => {
  visible.value = false;
  fields.credential = "";
});
</script>

<template>
  <ElDialog v-model="visible" :title="row ? '编辑服务器' : '新增服务器'" width="min(660px, 94vw)" top="7vh"
    :show-close="!submitting" :close-on-click-modal="false" :close-on-press-escape="!submitting"
    @close="clearTests" @closed="emit('close')">
    <div class="stack">
      <ElAlert v-if="message" type="error" show-icon :title="message" :closable="false" />
      <ElForm ref="form" class="form-grid" :model="fields" :rules="rules" :disabled="submitting || testing"
        label-position="top" @submit.prevent="submit">
        <ElFormItem label="服务器名称" prop="name" :error="errors.name">
          <ElInput v-model="fields.name" maxlength="64" placeholder="请输入服务器名称" />
        </ElFormItem>
        <ElFormItem label="云服务商" prop="cloudProvider" :error="errors.cloudProvider">
          <ElSpace>
            <ElRadioGroup v-model="fields.cloudProvider" aria-label="云服务商">
              <ElRadioButton v-for="provider in cloudProviders" :key="provider" :value="provider">{{ provider }}</ElRadioButton>
            </ElRadioGroup>
            <ElButton v-if="fields.cloudProvider" link type="primary" @click="fields.cloudProvider = undefined">清空</ElButton>
          </ElSpace>
        </ElFormItem>
        <ElFormItem label="主机地址" prop="host" :error="errors.host">
          <ElInput v-model="fields.host" placeholder="IP 地址或主机名" maxlength="128" />
        </ElFormItem>
        <ElFormItem label="端口" prop="port" :error="errors.port">
          <ElInputNumber v-model="fields.port" :validate-event="false" controls-position="right" />
        </ElFormItem>
        <ElFormItem label="连接账号" prop="account" :error="errors.account">
          <ElInput v-model="fields.account" placeholder="选填，测试连接时必填" maxlength="64" autocomplete="off" />
        </ElFormItem>
        <ElFormItem label="连接密钥" prop="credential" :error="errors.credential">
          <ServerCredentialInput ref="credentialInput" v-model="fields.credential" v-model:loading="loadingCredential"
            :server="server" @revealed="errors.credential = ''" />
        </ElFormItem>
        <ElFormItem v-if="!row" label="状态" prop="status">
          <ElSwitch v-model="fields.status" :active-value="1" :inactive-value="0" active-text="启用" inactive-text="停用" />
        </ElFormItem>
        <ElFormItem label="备注" prop="remark" :error="errors.remark" class="full-width">
          <ElInput v-model="fields.remark" type="textarea" maxlength="255" :rows="2" show-word-limit placeholder="选填" />
        </ElFormItem>
      </ElForm>
    </div>
    <template #footer>
      <ElButton :disabled="submitting" @click="visible = false">取消</ElButton>
      <ElButton class="connection-test" type="primary" plain native-type="button"
        :disabled="submitting || loadingCredential || testing" @click="testServer">{{ testing ? "测试中" : "测试" }}</ElButton>
      <ElButton type="primary" :disabled="loadingCredential || testing" :loading="submitting" @click="submit">保存</ElButton>
    </template>
  </ElDialog>
</template>

<style scoped>
.connection-test { min-width: calc(3em + var(--el-component-size)); }
.el-input-number { width: 100%; }
:deep(.el-form-item__error) { position: static; line-height: 1.5; }
</style>
