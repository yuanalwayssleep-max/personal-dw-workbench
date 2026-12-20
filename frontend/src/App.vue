<script setup lang="ts">
/**
 * 【文件说明】按访问权限切换账号入口和工作室布局。
 * 【上游调用】main.ts
 * 【模块依赖】Vue Router、AuthLayout、AppShell、useAuthStore
 * 【应用场景】身份验证通过后才挂载业务页面，失效时立即卸载工作区。
 */
import { RouterView, useRoute } from "vue-router";
import AppShell from "@/layouts/AppShell.vue";
import AuthLayout from "@/layouts/AuthLayout.vue";
import { useAuthStore } from "@/stores/auth";

const auth = useAuthStore();
const route = useRoute();
</script>

<template>
  <AuthLayout v-if="route.meta.public" :title="String(route.meta.title)">
    <RouterView :key="route.fullPath" />
  </AuthLayout>
  <AppShell v-else-if="auth.user"><RouterView /></AppShell>
</template>
