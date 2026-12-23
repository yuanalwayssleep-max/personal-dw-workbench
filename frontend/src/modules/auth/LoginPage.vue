<script setup lang="ts">
/**
 * 【页面名称】登录
 * 【页面路径】登录
 * 【页面业务场景描述】成员输入用户名和密码，验证通过后返回原业务页面或首页。
 */
import { onBeforeUnmount, reactive, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { Lock, User } from "@element-plus/icons-vue";
import type { InputInstance } from "element-plus";
import { safeRedirect } from "@/shared/utils/safeRedirect";
import { authApi } from "@/app/api/auth";
import { setAccessToken } from "@/shared/http/client";
import { restoreSession, useAuthStore } from "@/app/stores/auth";
import { useAccountForm } from "./useAccountForm";

const auth = useAuthStore();
const router = useRouter();
const redirect = safeRedirect(router, useRoute().query.redirect);
const credentials = reactive({ username: auth.registeredUsername, password: "" });
auth.registeredUsername = "";
const passwordInput = ref<InputInstance>();
const { form, busy, errors, message, submit } = useAccountForm();
let disposed = false;
onBeforeUnmount(() => { disposed = true; });

async function login() {
  credentials.username = credentials.username.trim();
  await submit(async () => {
    try {
      const session = await authApi.login({ ...credentials });
      if (disposed) return;
      setAccessToken(session.access_token);
      await restoreSession();
    } finally {
      credentials.password = "";
    }
    if (!disposed && auth.user) await router.replace(redirect ?? "/home");
  });
  if (message.value) passwordInput.value?.focus();
}
</script>

<template>
  <ElAlert v-if="message" :title="message" type="error" show-icon :closable="false" />
  <ElForm ref="form" :model="credentials" :disabled="busy" label-position="top" size="large" @submit.prevent="login">
    <ElFormItem label="用户名" prop="username" :error="errors.username" :rules="{ required: true, message: '请输入用户名' }">
      <ElInput v-model="credentials.username" :prefix-icon="User" placeholder="请输入用户名" autocomplete="username" />
    </ElFormItem>
    <ElFormItem label="密码" prop="password" :error="errors.password" :rules="{ required: true, message: '请输入密码' }">
      <ElInput ref="passwordInput" v-model="credentials.password" :prefix-icon="Lock" type="password"
        :validate-event="false" show-password placeholder="请输入密码" autocomplete="current-password" />
    </ElFormItem>
    <ElButton type="primary" native-type="submit" :loading="busy">登录</ElButton>
  </ElForm>
  <ElRow justify="space-between">
    <ElLink type="primary" :disabled="busy" @click="router.push({ name: 'register', query: { redirect } })">去注册</ElLink>
    <ElLink :disabled="busy" @click="router.push({ name: 'forgot-password', query: { redirect } })">忘记密码</ElLink>
  </ElRow>
</template>
