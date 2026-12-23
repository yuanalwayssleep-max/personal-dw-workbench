<script setup lang="ts">
/**
 * 【页面名称】数据库管理
 * 【页面路径】环境管理->数据库管理
 * 【页面业务场景描述】编辑四种数据库连接，联动默认端口，独立测试当前参数或校验并保存配置。
 */
import { onBeforeUnmount, reactive, ref, watch } from "vue";
import { ElMessage, type FormInstance, type FormRules } from "element-plus";
import { Connection } from "@element-plus/icons-vue";
import {
  connectionError, databaseConnections, databaseTypes, type DatabaseConnection, type DatabaseType,
} from "@/modules/environment/api/databaseConnections";

const props = defineProps<{
  envId: number;
  row?: DatabaseConnection;
  rows: DatabaseConnection[];
  disabled: boolean;
}>();
const emit = defineEmits<{ saved: [row: DatabaseConnection] }>();
const busy = defineModel<boolean>("busy", { required: true });
const form = ref<FormInstance>();
const action = ref<"test" | "save">();
const errors = ref<Record<string, string>>({});
const { row } = props;
const fields = reactive({
  connName: row?.connName ?? "",
  dbType: row?.dbType ?? "mysql",
  host: row?.host ?? "",
  port: String(row?.port ?? databaseTypes.mysql.port),
  databaseName: row?.databaseName ?? "",
  username: row?.username ?? "",
  password: "",
  extraParams: row?.extraParams ?? "",
});
let customPort = !!row && row.port !== databaseTypes[row.dbType].port;
let disposed = false;

function changeType(type: DatabaseType) {
  if (!customPort) fields.port = String(databaseTypes[type].port);
}
for (const key of Object.keys(fields) as (keyof typeof fields)[]) {
  watch(() => fields[key], () => { delete errors.value[key]; });
}
const rules: FormRules = {
  connName: [
    { required: true, whitespace: true, message: "请输入连接名称", trigger: "blur" },
    { validator: (_, name: string) => !props.rows.some(item => item.id !== row?.id && item.connName === name.trim()),
      message: "连接名称已存在", trigger: "blur" },
  ],
  dbType: [{ required: true, message: "请选择数据库类型", trigger: "change" }],
  host: [{ required: true, whitespace: true, message: "请输入主机地址", trigger: "blur" }],
  port: [
    { required: true, message: "请输入端口", trigger: "blur" },
    { validator: (_, value: string) => /^\d+$/.test(value) && Number(value) >= 1 && Number(value) <= 65535,
      message: "请输入 1 到 65535 之间的整数", trigger: ["blur", "change"] },
  ],
};

async function submit(kind: "test" | "save") {
  if (busy.value || action.value || props.disabled || !form.value) return;
  busy.value = true;
  action.value = kind;
  errors.value = {};
  const testing = kind === "test";
  try {
    const valid = testing ? form.value.validateField(["dbType", "host", "port"]) : form.value.validate();
    if (!await valid.catch(() => false) || disposed) return;
    const config = {
      dbType: fields.dbType, host: fields.host.trim(), port: Number(fields.port),
      databaseName: fields.databaseName.trim(), username: fields.username.trim(),
      password: fields.password, extraParams: fields.extraParams,
    };
    if (testing) {
      // 由服务端按编号核对连接目标并复用已保存的密码。
      const result = await databaseConnections.test(props.envId, { ...config, id: row?.id });
      if (disposed) return;
      if (result.success) ElMessage.success("连接成功");
      else ElMessage.error(result.message || "连接失败，请检查配置");
      return;
    }
    const saved = await databaseConnections.save(props.envId, row?.id, { ...config, connName: fields.connName.trim() });
    if (disposed) return;
    fields.password = "";
    emit("saved", saved);
    ElMessage.success("保存成功");
  } catch (error) {
    if (disposed) return;
    const result = connectionError(error, testing ? "测试连接失败，请重试" : "保存失败，请重试");
    errors.value = result.fields;
    ElMessage.error(result.message);
  } finally {
    action.value = undefined;
    if (!disposed) busy.value = false;
  }
}

onBeforeUnmount(() => { disposed = true; });
</script>

<template>
  <ElForm ref="form" :model="fields" :rules="rules" :disabled="disabled || busy" label-position="top"
    class="form-grid" scroll-to-error @submit.prevent="submit('save')">
    <ElFormItem label="连接名称" prop="connName" :error="errors.connName">
      <ElInput v-model="fields.connName" maxlength="128" placeholder="请输入连接名称" />
    </ElFormItem>
    <ElFormItem label="数据库类型" prop="dbType" :error="errors.dbType">
      <ElSelect v-model="fields.dbType" aria-label="数据库类型" @change="changeType">
        <ElOption v-for="(type, key) in databaseTypes" :key="key" :label="type.label" :value="key" />
      </ElSelect>
    </ElFormItem>
    <ElFormItem label="主机地址" prop="host" :error="errors.host">
      <ElInput v-model="fields.host" maxlength="255" placeholder="请输入 IP 地址或域名" />
    </ElFormItem>
    <ElFormItem label="端口" prop="port" :error="errors.port">
      <ElInput v-model="fields.port" inputmode="numeric" placeholder="1–65535" @input="customPort = true" />
    </ElFormItem>
    <ElFormItem class="full-width" label="数据库名" prop="databaseName" :error="errors.databaseName">
      <ElInput v-model="fields.databaseName" maxlength="128" placeholder="请输入数据库名" />
    </ElFormItem>
    <ElFormItem label="用户名" prop="username" :error="errors.username">
      <ElInput v-model="fields.username" maxlength="128" autocomplete="off" placeholder="请输入用户名" />
    </ElFormItem>
    <ElFormItem label="密码" prop="password" :error="errors.password">
      <ElInput v-model="fields.password" type="password" autocomplete="new-password" maxlength="255"
        :placeholder="row?.hasPassword ? '********' : '请输入密码'" />
    </ElFormItem>
    <ElFormItem class="full-width" label="附加参数" prop="extraParams" :error="errors.extraParams">
      <ElInput v-model="fields.extraParams" type="textarea" :rows="4" placeholder="每行填写一个 key=value" />
    </ElFormItem>
    <ElRow justify="end" class="full-width">
      <ElButton :icon="Connection" :loading="action === 'test'" @click="submit('test')">测试连接</ElButton>
      <ElButton type="primary" native-type="submit" :loading="action === 'save'">保存</ElButton>
    </ElRow>
  </ElForm>
</template>
