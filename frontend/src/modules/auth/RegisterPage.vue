<script setup lang="ts">
/**
 * 【页面名称】注册
 * 【页面路径】注册
 * 【页面业务场景描述】新成员提交账号申请，收到待审核提示后返回登录页。
 */
import { onBeforeUnmount, reactive, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import type { FormRules } from "element-plus";
import { authApi } from "@/app/api/auth";
import { safeRedirect } from "@/shared/utils/safeRedirect";
import { useAuthStore } from "@/app/stores/auth";
import { passwordRule, useAccountForm } from "./useAccountForm";

const auth = useAuthStore();
const router = useRouter();
const redirect = safeRedirect(router, useRoute().query.redirect);
const registration = reactive({ username: "", password: "", confirm_password: "" });
const { form, busy, errors, message, submit } = useAccountForm();
const registered = ref("");
const rules: FormRules = {
  username: [
    { required: true, message: "请输入用户名" },
    { pattern: /^[A-Za-z0-9_]{4,20}$/, message: "用户名需为 4-20 位字母、数字或下划线" },
  ],
  password: [{ required: true, message: "请输入密码" }, passwordRule],
  confirm_password: [
    { required: true, message: "请再次输入密码" },
    { validator: (_, value) => value === registration.password, message: "两次输入的密码不一致" },
  ],
};

let timer: number | undefined;
let disposed = false;
onBeforeUnmount(() => {
  disposed = true;
  window.clearTimeout(timer);
});

function backToLogin() {
  auth.registeredUsername = registered.value;
  void router.replace({ name: "login", query: { redirect } });
}

function register() {
  if (registered.value) return;
  registration.username = registration.username.trim();
  void submit(async () => {
    const user = await authApi.register({ ...registration });
    if (disposed) return;
    registration.password = registration.confirm_password = "";
    registered.value = user.username;
    timer = window.setTimeout(backToLogin, 2000);
  });
}
</script>

<template>
  <ElAlert v-if="registered" title="注册成功，请等待管理员审核通过后登录" type="success" show-icon :closable="false" />
  <ElAlert v-else-if="message" :title="message" type="error" show-icon :closable="false" />
  <ElForm ref="form" :model="registration" :rules="rules" :disabled="busy || !!registered"
    label-position="top" size="large" @submit.prevent="register">
    <ElFormItem label="用户名" prop="username" :error="errors.username">
      <ElInput v-model="registration.username" placeholder="4-20 位字母、数字或下划线"
        autocomplete="username" :validate-event="false" @input="errors.username = ''" />
    </ElFormItem>
    <ElFormItem label="密码" prop="password" :error="errors.password">
      <ElInput v-model="registration.password" type="password" autocomplete="new-password"
        :validate-event="false" placeholder="8-20 位，同时包含字母和数字" />
    </ElFormItem>
    <ElFormItem label="确认密码" prop="confirm_password" :error="errors.confirm_password">
      <ElInput v-model="registration.confirm_password" type="password" autocomplete="new-password"
        :validate-event="false" placeholder="请再次输入密码" />
    </ElFormItem>
    <ElButton type="primary" native-type="submit" :loading="busy">注册</ElButton>
  </ElForm>
  <ElLink type="primary" :disabled="busy" @click="backToLogin">返回登录</ElLink>
</template>
