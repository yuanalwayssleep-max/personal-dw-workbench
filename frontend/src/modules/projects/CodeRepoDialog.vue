<script setup lang="ts">
/**
 * 【页面名称】代码仓库
 * 【页面路径】项目管理->代码仓库
 * 【页面业务场景描述】登记 Git 仓库、默认分支与访问凭据，供仓库同步和代码开发复用。
 */
import { useDialogForm } from "@/shared/composables/useDialogForm";
import ManagementDialog from "@/shared/components/entity/ManagementDialog.vue";
import { onBeforeUnmount, reactive, ref } from "vue";
import { ElMessage, type FormRules } from "element-plus";
import { isAxiosError } from "axios";
import { codeRepoApi, codeRepoError, type CodeRepo } from "./api/codeRepo";

const props = defineProps<{ repo?: CodeRepo }>();
const emit = defineEmits<{ close: []; saved: []; refresh: [] }>();
const message = ref("");
const newRepoBranch = "dev_app";
const fields = reactive({
  projectDesc: props.repo?.projectDesc ?? "",
  repoUrl: props.repo?.repoUrl ?? "",
  defaultBranch: props.repo?.defaultBranch ?? newRepoBranch,
  accessToken: "",
  clearAccessToken: false,
});

function validUrl(value: string) {
  if (!/^https?:\/\/[^/?#@\s\\]+(?:\/[^\s?#\\]*)?$/i.test(value)) return false;
  try {
    return !!new URL(value).hostname;
  } catch {
    return false;
  }
}

const rules: FormRules = {
  projectDesc: [{ required: true, whitespace: true, message: "请输入仓库名称", trigger: "blur" }],
  repoUrl: [
    { required: true, whitespace: true, message: "请输入仓库地址", trigger: "blur" },
    {
      validator: (_rule, value, callback) => {
        if (validUrl(value.trim())) callback();
        else callback(new Error("请输入有效的 HTTP 或 HTTPS 地址，不能包含账号、密码、查询参数或片段"));
      },
      trigger: "blur",
    },
  ],
};

const { visible, saving, form, submit: save } = useDialogForm({
  prepare: () => { message.value = ""; },
  async save() {
    const changes = {
      projectDesc: fields.projectDesc.trim(),
      defaultBranch: fields.defaultBranch.trim() || (props.repo ? undefined : newRepoBranch),
      accessToken: fields.accessToken || undefined,
      clearAccessToken: fields.clearAccessToken,
    };
    if (props.repo) {
      await codeRepoApi.edit(props.repo.id, changes);
    } else {
      await codeRepoApi.create({ ...changes, repoUrl: fields.repoUrl.trim().replace(/\/+$/, "") });
    }
  },
  saved() {
    fields.accessToken = "";
    ElMessage.success(props.repo ? "修改后需重新同步才会更新知识库内容" : "请点击同步以载入代码");
    emit("saved");
  },
  failed(error) {
    message.value = codeRepoError(error, "保存失败，请重试");
    if (props.repo && isAxiosError(error) && [404, 409].includes(error.response?.status ?? 0)) {
      emit("refresh");
    }
  },
});

onBeforeUnmount(() => { fields.accessToken = ""; });
</script>

<template>
  <ManagementDialog v-model="visible" :saving="saving" :title="repo ? '编辑仓库' : '新增仓库'" width="min(540px, 92vw)"
    @closed="emit('close')">
    <div class="stack">
      <ElAlert v-if="message" :title="message" type="error" show-icon :closable="false" />
      <ElForm ref="form" label-position="top" :model="fields" :rules="rules" :disabled="saving" @submit.prevent="save">
        <ElFormItem label="仓库名称" prop="projectDesc">
          <ElInput v-model="fields.projectDesc" maxlength="1024" placeholder="请输入仓库名称" />
        </ElFormItem>
        <ElFormItem label="仓库地址" prop="repoUrl">
          <ElInput v-model="fields.repoUrl" :readonly="!!repo" maxlength="512" placeholder="https://host/group/repo.git" />
          <ElText size="small" type="info">
            {{ repo ? "登记后不可修改仓库地址" : "仅支持 HTTP 或 HTTPS；GitHub 凭据在下方配置" }}
          </ElText>
        </ElFormItem>
        <ElFormItem label="默认分支" prop="defaultBranch">
          <ElInput v-model="fields.defaultBranch" maxlength="128" :placeholder="repo ? '留空保留原分支' : '留空使用 ' + newRepoBranch" />
        </ElFormItem>
        <ElFormItem label="GitHub 访问凭据" prop="accessToken">
          <ElInput v-model="fields.accessToken" type="password" autocomplete="new-password" maxlength="1024"
            :disabled="fields.clearAccessToken"
            :placeholder="repo?.hasAccessToken ? '已配置，留空保留原凭据，输入新值可替换' : '公开仓库或已配置平台凭据时可留空'" />
          <ElText size="small" type="info">保存后用于仓库同步和自动化代码开发，不回显原凭据。</ElText>
          <ElCheckbox v-if="repo?.hasAccessToken" v-model="fields.clearAccessToken"
            @change="fields.accessToken = ''">清除已保存的仓库凭据</ElCheckbox>
        </ElFormItem>
        <ElRow justify="end">
          <ElButton @click="visible = false">取消</ElButton>
          <ElButton native-type="submit" type="primary" :loading="saving">保存</ElButton>
        </ElRow>
      </ElForm>
    </div>
  </ManagementDialog>
</template>

<style scoped>
:deep(.el-form-item__error) { position: static; line-height: 1.5; }
</style>
