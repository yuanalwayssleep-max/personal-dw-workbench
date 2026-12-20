<script setup lang="ts">
/**
 * 【页面名称】用户管理
 * 【页面路径】系统设置->用户管理
 * 【页面业务场景描述】管理员筛选注册申请、审核账号、管理启用状态或重置密码。
 */
import { nextTick, onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { ElMessage, ElTableColumn } from "element-plus";
import { isAxiosError } from "axios";
import { userAdminApi, type AuthUser, type UserAction, type UserFilter } from "@/api/auth";
import SectionCard from "@/components/SectionCard.vue";
import { useCompactScreen } from "@/composables/useCompactScreen";
import { useAuthStore } from "@/stores/auth";
import { networkError } from "@/views/auth/useAccountForm";
import ResetPasswordDialog from "./ResetPasswordDialog.vue";

const auth = useAuthStore();
const UserColumn = ElTableColumn<AuthUser>;
const router = useRouter();
const compact = useCompactScreen();
const username = ref("");
const status = ref<UserFilter>("pending");
const rows = ref<AuthUser[]>([]);
const page = ref(1);
const total = ref(0);
const loading = ref(false);
const errorMessage = ref("");
const changing = ref<number>();
const resetTarget = ref<AuthUser>();
const statuses = {
  pending: { label: "待审核", type: "warning", action: "approve", button: "通过", success: "已通过审核" },
  active: { label: "正常", type: "success", action: "disable", button: "禁用", success: "已禁用" },
  disabled: { label: "已禁用", type: "info", action: "enable", button: "启用", success: "已启用" },
} as const satisfies Record<AuthUser["status"], { action: UserAction } & Record<string, string>>;
const time = new Intl.DateTimeFormat("zh-CN", { dateStyle: "medium", timeStyle: "short", hour12: false });
const roleLabel = (user: AuthUser) => user.role === "admin" ? "管理员" : "普通用户";
let appliedUsername = "";
let sequence = 0;

function errorText(error: unknown) {
  return isAxiosError(error) && error.response && error.response.status < 500 ? error.message : networkError;
}

async function loadPage(number: number): Promise<void> {
  const request = ++sequence;
  loading.value = true;
  errorMessage.value = "";
  try {
    const result = await userAdminApi.list(appliedUsername, status.value, number);
    if (request !== sequence) return;
    // 通过或禁用末页最后一人后，回到仍有数据的最后一页。
    const last = Math.max(1, Math.ceil(result.total / result.page_size));
    if (number > last) return loadPage(last);
    rows.value = result.items;
    total.value = result.total;
    page.value = result.page;
  } catch (error) {
    if (request === sequence) errorMessage.value = errorText(error);
  } finally {
    if (request === sequence) loading.value = false;
  }
}

function search() {
  appliedUsername = username.value.trim();
  void loadPage(1);
}

async function change(user: AuthUser) {
  if (changing.value || loading.value) return;
  changing.value = user.id;
  const target = statuses[user.status];
  try {
    await userAdminApi.change(user.id, target.action);
    ElMessage.success(target.success);
    await loadPage(page.value);
  } catch (error) {
    ElMessage.error(errorText(error));
    if (isAxiosError(error) && [404, 409].includes(error.response?.status ?? 0)) await loadPage(page.value);
  } finally {
    changing.value = undefined;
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

onMounted(search);
</script>

<template>
  <SectionCard title="用户管理" shadow="never">
    <ElForm class="filters" :label-position="compact ? 'top' : 'right'" :disabled="!!changing" @submit.prevent="search">
      <ElFormItem label="用户名">
        <ElInput v-model="username" clearable placeholder="请输入用户名" maxlength="128" />
      </ElFormItem>
      <ElFormItem label="状态">
        <ElSelect v-model="status" aria-label="状态" @change="search">
          <ElOption label="全部" value="all" />
          <ElOption v-for="(item, key) in statuses" :key="key" :label="item.label" :value="key" />
        </ElSelect>
      </ElFormItem>
      <ElButton type="primary" native-type="submit" :loading="loading">查询</ElButton>
    </ElForm>

    <ElAlert v-if="errorMessage" type="error" :title="errorMessage" :closable="false" show-icon>
      <ElButton link type="primary" @click="search">重试</ElButton>
    </ElAlert>
    <ElSkeleton v-else-if="loading && !rows.length" :rows="4" animated />
    <ElEmpty v-else-if="!rows.length"
      :description="appliedUsername || status !== 'all' ? '暂无符合条件的用户' : '暂无数据'" />
    <template v-else>
      <ElTable v-loading="loading" :data="rows" row-key="id" stripe>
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
          <UserColumn label="角色" width="104">
            <template #default="{ row }">{{ roleLabel(row) }}</template>
          </UserColumn>
          <UserColumn label="注册时间" min-width="175">
            <template #default="{ row }">{{ time.format(new Date(row.created_at)) }}</template>
          </UserColumn>
        </template>
        <UserColumn label="操作" :width="compact ? 90 : 170" fixed="right">
          <template #default="{ row }">
            <ElSpace :direction="compact ? 'vertical' : 'horizontal'">
              <ElButton link :type="row.status === 'active' ? 'danger' : 'primary'" :loading="changing === row.id"
                :disabled="!!changing || row.id === auth.user?.id" @click="change(row)">
                {{ statuses[row.status].button }}
              </ElButton>
              <ElButton link type="primary" :disabled="!!changing" @click="resetTarget = row">重置密码</ElButton>
            </ElSpace>
          </template>
        </UserColumn>
      </ElTable>
      <ElRow v-if="total > 20" class="toolbar" justify="space-between" align="middle">
        <ElText>共 {{ total }} 条，每页 20 条</ElText>
        <ElPagination layout="prev, next" prev-text="上一页" next-text="下一页"
          :current-page="page" :page-size="20" :total="total" :disabled="loading || !!changing" @current-change="loadPage" />
      </ElRow>
    </template>
  </SectionCard>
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
