<script setup lang="ts">
/**
 * 【页面名称】用户授权
 * 【页面路径】系统设置->用户管理->授权
 * 【页面业务场景描述】超级管理员分配账号角色，保存后撤销该账号的会话。
 */
import { onMounted, onScopeDispose, ref } from "vue";
import { ElMessage } from "element-plus";
import { userAdminApi, type Access, type AuthUser } from "@/app/api/auth";

const props = defineProps<{ user: AuthUser }>();
const emit = defineEmits<{ close: []; saved: [] }>();
const visible = ref(true);
const access = ref<Access>();
const busy = ref(false);
const error = ref("");
const controller = new AbortController();
onScopeDispose(() => controller.abort());

async function load() {
  error.value = "";
  try {
    access.value = await userAdminApi.access(props.user.id, controller.signal);
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : "读取授权失败";
  }
}
onMounted(load);

function chooseRole(code: string, selected: boolean) {
  if (!access.value) return;
  const roles = access.value.roles.filter(role => role !== code && role !== "system_admin");
  if (selected) roles.push(code);
  access.value.roles = code === "system_admin" && selected ? [code] : roles;
}

async function save() {
  if (!access.value?.roles.length || busy.value) return;
  busy.value = true;
  error.value = "";
  try {
    await userAdminApi.saveAccess(props.user.id, { roles: access.value.roles });
    if (controller.signal.aborted) return;
    visible.value = false;
    ElMessage.success("已保存授权");
    emit("saved");
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : "保存授权失败";
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <ElDialog v-model="visible" :title="'授权给 ' + user.username" width="min(500px, 92vw)"
    :close-on-click-modal="false" :show-close="!busy" :close-on-press-escape="!busy" @closed="emit('close')">
    <ElAlert v-if="error" type="error" :title="error" :closable="false" show-icon>
      <ElButton v-if="!access" link type="primary" @click="load">重试</ElButton>
    </ElAlert>
    <ElSkeleton v-if="!access && !error" :rows="3" animated />
    <ElForm v-if="access" :disabled="busy" label-position="top" @submit.prevent="save">
      <ElFormItem label="角色" required>
        <ElSpace wrap>
          <ElCheckbox v-for="role in access.available_roles" :key="role.code"
            :model-value="access.roles.includes(role.code)" @change="chooseRole(role.code, $event === true)">
            {{ role.name }}
          </ElCheckbox>
        </ElSpace>
        <ElText type="info" size="small">系统管理员独立授权，选择后将替换其他角色。</ElText>
      </ElFormItem>
      <ElText type="info">修改授权后，该用户需要重新登录。</ElText>
    </ElForm>
    <template #footer>
      <ElButton :disabled="busy" @click="visible = false">取消</ElButton>
      <ElButton type="primary" :loading="busy" :disabled="!access?.roles.length" @click="save">保存授权</ElButton>
    </template>
  </ElDialog>
</template>
