<script setup lang="ts">
/**
 * 【页面名称】代码仓库知识库
 * 【页面路径】知识库->代码仓库知识库
 * 【页面业务场景描述】登记 Git 仓库，或修改已有仓库的项目描述与默认分支。
 */
import { reactive, ref } from "vue";
import { ElMessage, type FormInstance, type FormRules } from "element-plus";
import { isAxiosError } from "axios";
import { codeRepoApi, codeRepoError, type CodeRepo } from "@/api/codeRepo";

const props = defineProps<{ repo?: CodeRepo }>();
const emit = defineEmits<{ close: []; saved: []; refresh: [] }>();
const visible = ref(true);
const saving = ref(false);
const message = ref("");
const form = ref<FormInstance>();
const fields = reactive({
  repoUrl: props.repo?.repoUrl ?? "",
  projectDesc: props.repo?.projectDesc ?? "",
  defaultBranch: props.repo?.defaultBranch ?? "",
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
  projectDesc: [{ required: true, whitespace: true, message: "请输入项目描述", trigger: "blur" }],
};

async function save() {
  if (saving.value) return;
  saving.value = true;
  message.value = "";
  try {
    if (!await form.value?.validate().catch(() => false)) return;
    const changes = {
      projectDesc: fields.projectDesc.trim(),
      defaultBranch: fields.defaultBranch.trim() || undefined,
    };
    if (props.repo) {
      await codeRepoApi.edit(props.repo.id, changes);
      ElMessage.success("修改后需重新同步才会更新知识库内容");
    } else {
      await codeRepoApi.create({ ...changes, repoUrl: fields.repoUrl.trim().replace(/\/+$/, "") });
      ElMessage.success("请点击同步以载入代码");
    }
    visible.value = false;
    emit("saved");
  } catch (error) {
    message.value = codeRepoError(error, "保存失败，请重试");
    if (props.repo && isAxiosError(error) && [404, 409].includes(error.response?.status ?? 0)) {
      emit("refresh");
    }
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <ElDialog v-model="visible" :title="repo ? '编辑仓库' : '新增仓库'" width="min(540px, 92vw)"
    :close-on-click-modal="false" :close-on-press-escape="!saving" :show-close="!saving" @closed="emit('close')">
    <div class="stack">
      <ElAlert v-if="message" :title="message" type="error" show-icon :closable="false" />
      <ElForm ref="form" label-position="top" :model="fields" :rules="rules" :disabled="saving" @submit.prevent="save">
        <ElFormItem label="仓库地址" prop="repoUrl">
          <ElInput v-model="fields.repoUrl" :readonly="!!repo" maxlength="512" placeholder="https://host/group/repo.git" />
          <ElText size="small" type="info">
            {{ repo ? "登记后不可修改仓库地址" : "仅支持 HTTP 或 HTTPS，私有仓库使用平台预置凭据" }}
          </ElText>
        </ElFormItem>
        <ElFormItem label="项目描述" prop="projectDesc">
          <ElInput v-model="fields.projectDesc" type="textarea" :rows="4" maxlength="1024" show-word-limit
            placeholder="请输入项目描述" />
        </ElFormItem>
        <ElFormItem label="默认分支" prop="defaultBranch">
          <ElInput v-model="fields.defaultBranch" maxlength="128" :placeholder="repo ? '留空保留原分支' : '留空使用 main'" />
        </ElFormItem>
        <ElRow justify="end">
          <ElButton @click="visible = false">取消</ElButton>
          <ElButton native-type="submit" type="primary" :loading="saving">保存</ElButton>
        </ElRow>
      </ElForm>
    </div>
  </ElDialog>
</template>

<style scoped>
:deep(.el-form-item__error) { position: static; line-height: 1.5; }
</style>
