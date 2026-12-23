<script setup lang="ts">
/**
 * 【页面名称】服务器管理
 * 【页面路径】环境管理->服务器管理
 * 【页面业务场景描述】按权限查看连接密钥，提供当前密码用于测试，随表单保存用户修改的密码或私钥。
 */
import { computed, onBeforeUnmount, ref } from "vue";
import { ElMessage } from "element-plus";
import { Hide, View } from "@element-plus/icons-vue";
import { resourceError, servers, type ExecutionServer } from "@/modules/environment/api/servers";
import { useAuthStore } from "@/app/stores/auth";

const props = defineProps<{ server?: ExecutionServer }>();
const emit = defineEmits<{ revealed: [] }>();
const change = defineModel<string>({ required: true });
const loading = defineModel<boolean>("loading", { required: true });
const auth = useAuthStore();
const shown = ref(false);
const value = ref("");
const multiline = computed(() => /[\r\n]/.test(value.value));
const multilineEditor = ref(false);
const canView = computed(() => shown.value || value.value || !props.server?.hasCredential || auth.can("server.reveal"));
const actionLabel = computed(() => shown.value ? "隐藏密钥" : "查看密钥");
let original = "";
let disposed = false;

defineExpose({ getTestPassword: () => value.value });

// 只向父表单传递实际修改，查看后直接保存不会覆盖其他人刚更新的凭据。
function edit(input: string) {
  value.value = input;
  change.value = input === original ? "" : input;
}

function paste(event: ClipboardEvent) {
  const text = event.clipboardData?.getData("text/plain");
  if (!text || !/[\r\n]/.test(text)) return;
  // 单行输入框会丢弃换行，完整保留粘贴的私钥。
  event.preventDefault();
  if (text.length > 16384) return ElMessage.error("连接密钥不能超过 16384 个字符");
  edit(text);
  if (shown.value) multilineEditor.value = true;
}

async function toggle() {
  if (loading.value || !canView.value) return;
  if (shown.value) {
    shown.value = false;
    original = "";
    value.value = change.value;
    return;
  }
  if (!value.value && props.server?.hasCredential) {
    loading.value = true;
    try {
      const result = await servers.revealCredential(props.server.id);
      if (disposed) return;
      original = result.credential;
      value.value = original;
      emit("revealed");
    } catch (error) {
      if (!disposed) ElMessage.error(resourceError(error, "密钥读取失败，请重试").message);
      return;
    } finally {
      if (!disposed) loading.value = false;
    }
  }
  // 同一次编辑期间保持控件类型，删掉最后一个换行也不会失焦。
  multilineEditor.value = multiline.value;
  shown.value = true;
}

onBeforeUnmount(() => {
  disposed = true;
  original = "";
  value.value = "";
});
</script>

<template>
  <div v-if="shown && multilineEditor" class="credential-input multiline-editor">
    <ElInput type="textarea" :model-value="value" :autosize="{ minRows: 2, maxRows: 7 }" resize="none"
      autocomplete="off" autocapitalize="off" autocorrect="off" spellcheck="false" maxlength="16384"
      :placeholder="server?.hasCredential ? '留空不修改' : '密钥或密码（选填）'" @update:model-value="edit" />
    <ElButton link :icon="Hide" :aria-label="actionLabel" :title="actionLabel" :aria-pressed="shown" @click="toggle" />
  </div>
  <ElInput v-else class="credential-input" :type="shown ? 'text' : 'password'"
    :model-value="multiline ? '' : value" :disabled="loading" :autocomplete="shown ? 'off' : 'new-password'"
    autocapitalize="off" autocorrect="off" spellcheck="false" maxlength="16384" @paste="paste" @update:model-value="edit"
    :placeholder="multiline ? '已输入多行密钥' : server?.hasCredential ? '********' : '密钥或密码（选填）'">
    <template #suffix>
      <ElButton v-if="canView" link :icon="shown ? Hide : View" :loading="loading"
        :aria-label="actionLabel" :title="actionLabel" :aria-pressed="shown" @mousedown.prevent @click.stop="toggle" />
    </template>
  </ElInput>
</template>

<style scoped>
.credential-input .el-button { font-size: var(--el-font-size-medium); }
/* Element Plus 多行输入框没有 suffix 插槽，在右上角为同一个操作预留空间。 */
.multiline-editor { position: relative; width: 100%; }
.multiline-editor :deep(.el-textarea__inner) { padding-right: 40px; }
.multiline-editor .el-button { position: absolute; top: 4px; right: 11px; }
</style>
