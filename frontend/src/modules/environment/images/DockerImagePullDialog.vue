<script setup lang="ts">
/**
 * 【页面名称】Docker 镜像管理
 * 【页面路径】环境管理->Docker 镜像管理
 * 【页面业务场景描述】选择服务器和预设镜像，提交后台拉取任务，服务端受理后关闭弹窗。
 */
import { computed, reactive, ref } from "vue";
import type { FormInstance, FormRules } from "element-plus";
import { Download } from "@element-plus/icons-vue";
import { useCompactScreen } from "@/shared/composables/useCompactScreen";
import type { ImagePreset, ImageServer } from "@/modules/environment/api/dockerImages";
import { useDockerImagePullStore } from "./dockerImagePulls";

const props = defineProps<{ servers: ImageServer[]; serverId?: number; presets: ImagePreset[] }>();
const emit = defineEmits<{ close: []; submitted: [serverId: number] }>();
const pulls = useDockerImagePullStore();
const visible = ref(true);
const compact = useCompactScreen();
const form = ref<FormInstance>();
const fields = reactive({ serverId: props.serverId, images: [] as string[] });
const submitting = ref(false);
const unavailable = computed(() => !props.presets.length || submitting.value || pulls.submitting);
const rules: FormRules = {
  serverId: [{ required: true, type: "number", message: "请选择服务器", trigger: "change" }],
  images: [
    { required: true, type: "array", min: 1, message: "请至少选择一个镜像", trigger: "change" },
    { validator: (_, values: string[]) => values.every(key => props.presets.some(item => item.key === key)),
      message: "请选择预设镜像", trigger: "change" },
  ],
};

async function submit() {
  if (!form.value || unavailable.value) return;
  submitting.value = true;
  try {
    if (!await form.value.validate().catch(() => false) || fields.serverId == null) return;
    if (await pulls.submit(fields.serverId, [...fields.images])) {
      visible.value = false;
      emit("submitted", fields.serverId);
    }
  } finally {
    submitting.value = false;
  }
}
</script>

<template>
  <ElDialog v-model="visible" title="镜像拉取" width="min(860px, 94vw)" top="8vh" :close-on-click-modal="false"
    :close-on-press-escape="!submitting" :show-close="!submitting" @closed="emit('close')">
    <div class="stack" :class="{ compact }">
      <ElForm id="pull-images" ref="form" :model="fields" :rules="rules" :disabled="unavailable"
        :label-position="compact ? 'top' : 'right'" label-width="auto" @submit.prevent="submit">
        <ElFormItem label="服务器" prop="serverId">
          <ElSelect v-model="fields.serverId" placeholder="请选择服务器" filterable clearable>
            <ElOption v-for="server in servers" :key="server.id" :label="server.name" :value="server.id" />
          </ElSelect>
        </ElFormItem>
        <ElFormItem label="镜像" prop="images">
          <ElCheckboxGroup v-model="fields.images" class="image-options" aria-label="镜像">
            <ElCheckbox v-for="image in presets" :key="image.key" :value="image.key" border
              :disabled="pulls.isPending(fields.serverId, image.key) && !fields.images.includes(image.key)"
              :title="pulls.isPending(fields.serverId, image.key) ? '已有拉取任务' : undefined">{{ image.label }}</ElCheckbox>
          </ElCheckboxGroup>
        </ElFormItem>
      </ElForm>
    </div>
    <template #footer>
      <ElButton :disabled="submitting" @click="visible = false">取消</ElButton>
      <ElButton type="primary" native-type="submit" form="pull-images" :icon="Download"
        :disabled="unavailable" :loading="submitting">{{ submitting ? "提交中" : "确定" }}</ElButton>
    </template>
  </ElDialog>
</template>

<style scoped>
.image-options {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(130px, 1fr));
  gap: 10px;
  width: 100%;
}
.image-options .el-checkbox { margin: 0; height: 40px; }
.image-options .el-checkbox.is-checked { background: var(--el-color-primary-light-9); }
.compact .image-options { grid-template-columns: repeat(auto-fit, minmax(120px, 1fr)); gap: 8px; }
.compact .image-options .el-checkbox { padding-inline: 8px; }
</style>
