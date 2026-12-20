<script setup lang="ts">
/**
 * 【页面名称】用户管理
 * 【页面路径】系统设置->用户管理
 * 【页面业务场景描述】管理员为选定账号设置新密码，确认后撤销该账号的全部会话。
 */
import { reactive, ref } from "vue";
import { userAdminApi, type AuthUser } from "@/api/auth";
import { passwordRule, useAccountForm } from "@/views/auth/useAccountForm";

const props = defineProps<{ user: AuthUser; compact: boolean }>();
const emit = defineEmits<{ close: []; reset: [] }>();
const visible = ref(true);
const password = reactive({ new_password: "" });
const { form, busy, errors, message, submit } = useAccountForm();
const rules = [{ required: true, message: "请输入新密码" }, passwordRule];

function reset() {
  void submit(async () => {
    await userAdminApi.resetPassword(props.user.id, password.new_password);
    password.new_password = "";
    visible.value = false;
    emit("reset");
  });
}
</script>

<template>
  <ElDialog v-model="visible" title="重置密码" width="min(420px, 92vw)" :show-close="!busy"
    :close-on-click-modal="false" :close-on-press-escape="!busy" @closed="emit('close')">
    <div class="stack">
      <ElText>重置 {{ user.username }} 的密码后，该用户需要重新登录。</ElText>
      <ElAlert v-if="message" :title="message" type="error" :closable="false" show-icon />
      <ElForm ref="form" :model="password" :disabled="busy" label-position="top" @submit.prevent="reset">
        <ElFormItem label="新密码" prop="new_password" :error="errors.new_password" :rules="rules">
          <ElInput v-model="password.new_password" type="password" autocomplete="new-password"
            placeholder="8-20 位，同时包含字母和数字" :validate-event="false" />
        </ElFormItem>
        <ElRow justify="end" :class="{ 'stacked-actions': compact }">
          <ElButton @click="visible = false">取消</ElButton>
          <ElButton type="primary" native-type="submit" :loading="busy">确认</ElButton>
        </ElRow>
      </ElForm>
    </div>
  </ElDialog>
</template>

<style scoped>
.stacked-actions { gap: 10px; }
.stacked-actions .el-button { margin: 0; width: 100%; }
:deep(.el-form-item__error) { position: static; line-height: 1.5; }
</style>
