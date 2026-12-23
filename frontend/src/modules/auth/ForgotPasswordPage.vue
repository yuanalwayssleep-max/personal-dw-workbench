<script setup lang="ts">
/**
 * 【页面名称】忘记密码
 * 【页面路径】忘记密码
 * 【页面业务场景描述】忘记密码的成员查看重置方式，然后返回登录页。
 */
import { useRoute, useRouter } from "vue-router";
import { safeRedirect } from "@/shared/utils/safeRedirect";

const router = useRouter();
const redirect = safeRedirect(router, useRoute().query.redirect);
</script>

<template>
  <ElText>本系统暂不支持自助找回密码，请联系管理员重置密码</ElText>
  <ElButton size="large" type="primary" @click="router.replace({ name: 'login', query: { redirect } })">
    返回登录
  </ElButton>
</template>
