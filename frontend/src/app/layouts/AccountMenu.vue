<script setup lang="ts">
/**
 * 【文件说明】显示当前用户名、角色以及可用的账号操作。
 * 【上游调用】AppShell.vue
 * 【模块依赖】Element Plus、Vue Router、authApi、useAuthStore、useWorkspaceStore
 * 【应用场景】登录成员查看账号身份、确认草稿后退出工作室。
 */
import { nextTick, ref } from "vue";
import { useRouter } from "vue-router";
import { isAxiosError } from "axios";
import { ElMessage } from "element-plus";
import { ArrowDown, User } from "@element-plus/icons-vue";
import { authApi, roleLabel } from "@/app/api/auth";
import { getAccessToken } from "@/shared/http/client";
import { useAuthStore } from "@/app/stores/auth";
import { useWorkspaceStore } from "@/app/stores/workspace";

defineProps<{ compact: boolean }>();
const auth = useAuthStore();
const workspace = useWorkspaceStore();
const router = useRouter();
const leaving = ref(false);

async function logout() {
  if (leaving.value) return;
  leaving.value = true;
  if (!await workspace.canLeaveWorkspace()) {
    leaving.value = false;
    return;
  }
  const token = getAccessToken();
  try {
    await authApi.logout();
  } catch (error) {
    if (!isAxiosError(error) || error.response?.status !== 401) {
      ElMessage.warning("已退出当前页面，网络异常，未能确认服务端会话已撤销");
    }
  }
  if (token !== getAccessToken()) return;
  auth.clear();
  await nextTick();
  await router.replace({ name: "login" });
}
</script>

<template>
  <ElDropdown v-if="compact" class="account-dropdown" trigger="click" placement="bottom-end">
    <ElButton text :icon="User" :loading="leaving">
      <ElText truncated class="username">{{ auth.user?.username }}</ElText>
      <ElIcon class="el-icon--right"><ArrowDown /></ElIcon>
    </ElButton>
    <template #dropdown>
      <ElDropdownMenu>
        <ElDropdownItem disabled>{{ auth.user?.username }} · {{ roleLabel(auth.user) }}</ElDropdownItem>
        <ElDropdownItem @click="logout">退出登录</ElDropdownItem>
      </ElDropdownMenu>
    </template>
  </ElDropdown>
  <ElSpace v-else>
    <ElIcon><User /></ElIcon>
    <ElText truncated class="username" :title="auth.user?.username">{{ auth.user?.username }}</ElText>
    <ElTag size="small" effect="plain">{{ roleLabel(auth.user) }}</ElTag>
    <ElButton text :loading="leaving" @click="logout">退出登录</ElButton>
  </ElSpace>
</template>

<style scoped>
.account-dropdown { margin-left: auto; }
.username { max-width: 10em; }
.account-dropdown .username { max-width: 24vw; }
</style>
