<script setup lang="ts">
/**
 * 【页面名称】用户管理
 * 【页面路径】系统设置->用户管理
 * 【页面业务场景描述】管理员筛选注册申请、审核账号、管理启用状态或重置密码。
 */
import ResizableTable from "@/shared/components/ResizableTable.vue";
import { nextTick, onScopeDispose, ref } from "vue";
import { useRouter } from "vue-router";
import { ElMessage, ElTableColumn } from "element-plus";
import { isAxiosError } from "axios";
import { roleLabel, userAdminApi, type AuthUser, type UserAction, type UserFilter } from "@/app/api/auth";
import SectionCard from "@/shared/components/SectionCard.vue";
import { useCompactScreen } from "@/shared/composables/useCompactScreen";
import { usePagedQuery } from "@/shared/composables/usePagedQuery";
import { useAuthStore } from "@/app/stores/auth";
import { networkError } from "@/modules/auth";
import AccessDialog from "./AccessDialog.vue";
import ResetPasswordDialog from "./ResetPasswordDialog.vue";

const auth = useAuthStore();
const UserColumn = ElTableColumn<AuthUser>;
const router = useRouter();
const compact = useCompactScreen();
const { draft, filter, rows, page, total, pageSize, loading, error: errorMessage, search, loadPage } = usePagedQuery({
  initial: () => ({ username: "", status: "pending" as UserFilter }),
  normalize: values => ({ username: values.username.trim(), status: values.status }),
  query: userAdminApi.list,
  message: errorText,
});
const changing = ref<number>();
const accessTarget = ref<AuthUser>();
const resetTarget = ref<AuthUser>();
const statuses = {
  pending: { label: "待审核", type: "warning", action: "approve", button: "通过", success: "已通过审核" },
  active: { label: "正常", type: "success", action: "disable", button: "禁用", success: "已禁用" },
  disabled: { label: "已禁用", type: "info", action: "enable", button: "启用", success: "已启用" },
} as const satisfies Record<AuthUser["status"], { action: UserAction } & Record<string, string>>;
const time = new Intl.DateTimeFormat("zh-CN", { dateStyle: "medium", timeStyle: "short", hour12: false });
let disposed = false;
onScopeDispose(() => { disposed = true; });

function errorText(error: unknown) {
  return isAxiosError(error) && error.response && error.response.status < 500 ? error.message : networkError;
}

function canManage(user: AuthUser) {
  return auth.can("*") || (auth.can("users.manage") && user.role !== "admin" && !user.roles?.includes("system_admin"));
}

async function change(user: AuthUser) {
  if (changing.value || loading.value) return;
  changing.value = user.id;
  const target = statuses[user.status];
  try {
    await userAdminApi.change(user.id, target.action);
    if (disposed) return;
    ElMessage.success(target.success);
    await loadPage(page.value);
  } catch (error) {
    if (disposed) return;
    ElMessage.error(errorText(error));
    if (isAxiosError(error) && [404, 409].includes(error.response?.status ?? 0)) await loadPage(page.value);
  } finally {
    if (!disposed) changing.value = undefined;
  }
}

async function passwordReset() {
  ElMessage.success("密码已重置");
  if (resetTarget.value?.id === auth.user?.id) {
    auth.clear();
    await nextTick();
    await router.replace({ name: "login" });
  }
}
</script>

<template>
  <SectionCard title="用户管理" shadow="never">
    <ElForm class="filters" :label-position="compact ? 'top' : 'right'" :disabled="!!changing" @submit.prevent="search">
      <ElFormItem label="用户名">
        <ElInput v-model="draft.username" clearable placeholder="请输入用户名" maxlength="128" />
      </ElFormItem>
      <ElFormItem label="状态">
        <ElSelect v-model="draft.status" aria-label="状态" @change="search">
          <ElOption label="全部" value="all" />
          <ElOption v-for="(item, key) in statuses" :key="key" :label="item.label" :value="key" />
        </ElSelect>
      </ElFormItem>
      <ElButton type="primary" native-type="submit" :loading="loading">查询</ElButton>
    </ElForm>

    <ElAlert v-if="errorMessage" type="error" :title="errorMessage" :closable="false" show-icon>
      <ElButton link type="primary" @click="loadPage(page)">重试</ElButton>
    </ElAlert>
    <ElSkeleton v-else-if="loading && !rows.length" :rows="4" animated />
    <ElEmpty v-else-if="!rows.length"
      :description="filter.username || filter.status !== 'all' ? '暂无符合条件的用户' : '暂无数据'" />
    <template v-else>
      <ResizableTable v-loading="loading" :data="rows" row-key="id" stripe>
        <UserColumn v-if="compact" label="账号信息">
          <template #default="{ row }">
            <strong>{{ row.username }}</strong>
            <div>{{ roleLabel(row) }} · {{ statuses[row.status].label }}</div>
            <ElText type="info" size="small">{{ time.format(new Date(row.created_at)) }}</ElText>
          </template>
        </UserColumn>
        <template v-else>
          <UserColumn prop="username" label="用户名" min-width="132" show-overflow-tooltip />
          <UserColumn label="状态" width="104">
            <template #default="{ row }">
              <ElTag :type="statuses[row.status].type">{{ statuses[row.status].label }}</ElTag>
            </template>
          </UserColumn>
          <UserColumn label="角色" min-width="130">
            <template #default="{ row }">{{ roleLabel(row) }}</template>
          </UserColumn>
          <UserColumn label="注册时间" min-width="175">
            <template #default="{ row }">{{ time.format(new Date(row.created_at)) }}</template>
          </UserColumn>
        </template>
        <UserColumn label="操作" :resizable="false" :width="compact ? 90 : auth.can('*') ? 210 : 170" fixed="right">
          <template #default="{ row }">
            <ElText v-if="!canManage(row)" type="info">受保护</ElText>
            <ElSpace v-else :direction="compact ? 'vertical' : 'horizontal'">
              <ElButton v-if="auth.can('*') && row.role !== 'admin' && row.id !== auth.user?.id" link type="primary"
                :disabled="!!changing" @click="accessTarget = row">授权</ElButton>
              <ElButton link :type="row.status === 'active' ? 'danger' : 'primary'" :loading="changing === row.id"
                :disabled="!!changing || row.id === auth.user?.id" @click="change(row)">
                {{ statuses[row.status].button }}
              </ElButton>
              <ElButton link type="primary" :disabled="!!changing" @click="resetTarget = row">重置密码</ElButton>
            </ElSpace>
          </template>
        </UserColumn>
      </ResizableTable>
      <ElRow v-if="total > pageSize" class="toolbar" justify="space-between" align="middle">
        <ElText>共 {{ total }} 条，每页 {{ pageSize }} 条</ElText>
        <ElPagination layout="prev, next" prev-text="上一页" next-text="下一页"
          :current-page="page" :page-size="pageSize" :total="total" :disabled="loading || !!changing" @current-change="loadPage" />
      </ElRow>
    </template>
  </SectionCard>
  <AccessDialog v-if="accessTarget" :user="accessTarget" @close="accessTarget = undefined" @saved="loadPage(page)" />
  <ResetPasswordDialog v-if="resetTarget" :user="resetTarget" :compact="compact"
    @close="resetTarget = undefined" @reset="passwordReset" />
</template>

<style scoped>
.filters {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, calc(35% - 6px))) 1fr;
  gap: 12px;
  align-items: start;
}
.filters .el-form-item { margin: 0; min-width: 0; }
.filters .el-button { justify-self: end; }
.workbench--compact .filters { grid-template-columns: minmax(0, 1fr); }
.workbench--compact .filters .el-button { width: 100%; }
.workbench--compact .el-table strong { overflow-wrap: anywhere; }
</style>
