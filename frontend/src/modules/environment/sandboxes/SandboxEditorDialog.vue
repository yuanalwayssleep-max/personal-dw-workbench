<script setup lang="ts">
/**
 * 【页面名称】沙箱管理
 * 【页面路径】环境管理->沙箱管理
 * 【页面业务场景描述】创建时按服务器多选镜像，编辑时可调整各服务配置。
 */
import { computed, nextTick, ref, watch, onUnmounted } from "vue";
import { ElMessage } from "element-plus";
import { Plus, Delete } from "@element-plus/icons-vue";
import ManagementDialog from "@/shared/components/entity/ManagementDialog.vue";
import { useLatestRequest } from "@/shared/composables/useLatestRequest";
import { resourceError, type ServerOption } from "../api/servers";
import { dockerImages, type DockerImage } from "../api/dockerImages";
import { sandboxes, type Details, type SandboxInput, type Service } from "../api/sandboxes";

const props = defineProps<{ servers: ServerOption[]; detail?: Details }>();
const emit = defineEmits<{ close: []; saved: [] }>();
const visible = ref(true);
const name = ref(props.detail?.sandboxName ?? "");
const serverId = ref(props.detail?.serverId);
const imageIds = ref<number[]>([]);
const images = ref<DockerImage[]>([]);
const loading = ref(false);
const pending = ref<"save" | "preview">();
const canSubmit = computed(() => !loading.value && !pending.value && !!name.value.trim()
  && !!serverId.value && (!!props.detail || imageIds.value.length > 0));
const imageError = ref("");
const error = ref("");
const preview = ref("");
const previewBox = ref<HTMLElement>();
const request = useLatestRequest();
let disposed = false;
onUnmounted(() => { disposed = true; });
let sequence = 0;
type Variable = { name: string; value: string; saved: boolean };
function draft(service?: Service) {
  return {
    key: ++sequence, serviceName: service?.serviceName ?? "", imageId: service?.imageId ?? undefined,
    serviceType: service?.serviceType ?? "normal", workingDir: service?.workingDir ?? "",
    command: service?.command ?? "", ports: service?.ports.join(", ") ?? "", volumes: service?.volumes.join(", ") ?? "",
    variables: Object.keys(service?.environment ?? {}).map(name => ({ name, value: "", saved: true } as Variable)),
  };
}
type Draft = ReturnType<typeof draft>;
const list = ref(props.detail?.services.map(draft) ?? []);

async function loadImages() {
  const signal = request.start();
  const id = serverId.value;
  images.value = [];
  imageError.value = "";
  loading.value = !!id;
  if (!id) return;
  try {
    const result: DockerImage[] = [];
    for (let page = 1; ; page++) {
      const data = await dockerImages.list({ serverId: id, keyword: "" }, page, signal);
      if (signal.aborted) return;
      result.push(...data.list);
      if (!data.list.length || result.length >= data.total) break;
    }
    images.value = result.filter(image => image.serverId === id && image.id && image.imageId);
    if (!images.value.length) imageError.value = "暂无可用镜像，请先在 Docker 镜像管理拉取镜像";
  } catch (cause) {
    if (!signal.aborted) imageError.value = resourceError(cause, "加载镜像失败").message;
  } finally {
    if (!signal.aborted) loading.value = false;
  }
}
watch(serverId, () => {
  imageIds.value = [];
  void loadImages();
}, { immediate: true });
watch([name, imageIds, list], () => { error.value = preview.value = ""; }, { deep: true });

function selectImage(row: Draft) {
  const image = images.value.find(item => item.id === row.imageId);
  if (!image) return;
  const base = image.imageName.toLowerCase().replace(/[^a-z0-9_-]/g, "-").slice(0, 58);
  if (!row.serviceName) {
    const prefix = /^[a-z]/.test(base) ? base : "service";
    row.serviceName = prefix;
    for (let i = 2; list.value.some(item => item !== row && item.serviceName === row.serviceName); i++)
      row.serviceName = prefix + "-" + i;
    row.serviceType = ["node", "python"].includes(base) ? "development" : "normal";
    if (base === "postgres" || base === "mysql") {
      row.variables.push({ name: base === "postgres" ? "POSTGRES_PASSWORD" : "MYSQL_ROOT_PASSWORD", value: "", saved: false });
      row.volumes = row.serviceName + (base === "mysql" ? ":/var/lib/mysql" :
        parseInt(image.tag) < 18 ? ":/var/lib/postgresql/data" : ":/var/lib/postgresql");
    }
  }
}
const split = (value: string) => value.split(/[,，]/).map(item => item.trim()).filter(Boolean);
function config(): SandboxInput {
  const sandboxName = name.value.trim();
  const id = serverId.value;
  if (!sandboxName || !id) throw new Error("请填写沙箱名称并选择服务器");
  if (!props.detail) {
    if (!imageIds.value.length) throw new Error("请至少选择一个镜像");
    return { sandboxName, serverId: id, imageIds: [...imageIds.value] };
  }
  const services = list.value.map((row, index): Service => {
    if (!row.imageId || !images.value.some(item => item.id === row.imageId))
      throw new Error("请为第 " + (index + 1) + " 个服务选择可用镜像");
    if (!/^[a-z][a-z0-9_-]{0,62}$/.test(row.serviceName))
      throw new Error("服务名以小写字母开头，只能使用小写字母、数字、下划线和短横线");
    const entries = row.variables.map(v => {
      if (!/^[A-Za-z_][A-Za-z0-9_]*$/.test(v.name) || (!v.saved && !v.value))
        throw new Error("请在高级配置中填写 " + row.serviceName + " 的环境变量名和值");
      return [v.name, v.value || null] as const;
    });
    if (new Set(entries.map(([key]) => key)).size !== entries.length) throw new Error("同一服务不能重复设置环境变量");
    return {
      serviceName: row.serviceName, imageId: row.imageId, serviceType: row.serviceType,
      workingDir: row.workingDir, command: row.command, ports: split(row.ports), volumes: split(row.volumes),
      environment: Object.fromEntries(entries),
    };
  });
  return { sandboxName, serverId: id, services, updatedAt: props.detail.updatedAt };
}
async function submit(action: "preview" | "save") {
  if (pending.value || loading.value) return;
  error.value = "";
  let body: SandboxInput;
  try { body = config(); } catch (cause) { error.value = (cause as Error).message; return; }
  pending.value = action;
  try {
    if (action === "preview") {
      for (const service of "services" in body ? body.services : []) {
        for (const key of Object.keys(service.environment))
          if (service.environment[key] !== null) service.environment[key] = "preview";
      }
      const result = await sandboxes.preview(body, props.detail?.id);
      if (disposed) return;
      preview.value = result.composeContent;
      await nextTick();
      previewBox.value?.scrollIntoView({ block: "nearest" });
    } else {
      await sandboxes.save(body, props.detail?.id);
      if (disposed) return;
      ElMessage.success("配置已保存到服务器，启动后生效");
      emit("saved");
      visible.value = false;
    }
  } catch (cause) {
    const info = resourceError(cause, "保存或校验失败，请刷新后核对");
    if (!disposed) error.value = Object.values(info.fields)[0] || info.message;
  } finally { pending.value = undefined; }
}
</script>

<template>
  <ManagementDialog v-model="visible" :title="detail ? '编辑沙箱' : '创建沙箱'" :width="detail ? 'min(790px, 96vw)' : 'min(540px, 96vw)'" :top="detail ? '5vh' : '12vh'"
    :saving="!!pending" append-to-body @closed="emit('close')">
    <ElScrollbar max-height="63vh">
      <ElForm label-position="top" :disabled="!!pending" @submit.prevent>
        <ElRow :gutter="14">
          <ElCol :xs="24" :sm="detail ? 12 : 24"><ElFormItem label="沙箱名称" required>
            <ElInput v-model="name" maxlength="128" show-word-limit placeholder="例如 数据分析开发环境" />
          </ElFormItem></ElCol>
          <ElCol :xs="24" :sm="detail ? 12 : 24"><ElFormItem label="服务器" required>
            <ElInput v-if="detail" :model-value="detail.serverName" disabled />
            <ElSelect v-else v-model="serverId" filterable placeholder="请选择服务器" no-data-text="暂无已启用的服务器">
              <ElOption v-for="server in servers" :key="server.id" :value="server.id" :label="server.name" />
            </ElSelect>
          </ElFormItem></ElCol>
        </ElRow>
        <ElFormItem v-if="!detail" label="镜像" required>
          <ElSelect v-model="imageIds" multiple filterable clearable :multiple-limit="32" :loading="loading"
            :disabled="!serverId || loading" :reserve-keyword="false"
            :placeholder="serverId ? '请选择一个或多个镜像' : '请先选择服务器'">
            <ElOption v-for="img in images" :key="img.id" :value="img.id!" :label="img.repository + ':' + img.tag" />
          </ElSelect>
          <ElText type="info" size="small">默认用于开发，自动生成服务名和所需的数据库密码。</ElText>
        </ElFormItem>
        <ElAlert v-if="imageError" :title="imageError" type="warning" :closable="false">
          <ElButton link type="primary" @click="loadImages">刷新镜像</ElButton>
        </ElAlert>
        <ElRow v-if="detail" justify="space-between" align="middle">
          <strong>服务配置</strong>
          <ElButton link type="primary" :icon="Plus" :disabled="list.length >= 32" @click="list.push(draft())">添加服务</ElButton>
        </ElRow>
        <ElCard v-for="(row,index) in list" :key="row.key" shadow="never" class="service">
          <ElRow :gutter="10" align="middle">
            <ElCol :xs="24" :sm="10"><ElFormItem label="镜像" required>
              <ElSelect v-model="row.imageId" filterable :disabled="!serverId || loading" :loading="loading"
                :placeholder="serverId ? '选择本地镜像' : '请先选择服务器'" @change="selectImage(row)">
                <ElOption v-for="img in images" :key="img.id" :label="img.repository + ':' + img.tag" :value="img.id!" />
              </ElSelect>
            </ElFormItem></ElCol>
            <ElCol :xs="12" :sm="6"><ElFormItem label="服务名称" required>
              <ElInput v-model.trim="row.serviceName" maxlength="63" placeholder="自动生成" />
            </ElFormItem></ElCol>
            <ElCol :xs="9" :sm="6"><ElFormItem label="用途">
              <ElSelect v-model="row.serviceType">
                <ElOption value="normal" label="普通服务" /><ElOption value="development" label="开发环境" />
              </ElSelect>
            </ElFormItem></ElCol>
            <ElCol :xs="3" :sm="2">
              <ElButton link type="danger" :icon="Delete" :disabled="list.length === 1" :aria-label="'移除服务 ' + (index+1)" @click="list.splice(index,1)" />
            </ElCol>
          </ElRow>
          <ElText v-if="row.serviceType === 'development'" type="info" size="small">默认共享 workspace 卷，工作目录 /workspace，运行 sleep infinity 保持容器在线。</ElText>
          <details :open="row.variables.length > 0">
            <summary>高级配置{{ row.variables.length ? ' · 环境变量 ' + row.variables.length : '' }}</summary>
            <ElRow :gutter="12">
              <ElCol :xs="24" :sm="12"><ElFormItem label="启动命令"><ElInput v-model="row.command" placeholder="留空使用默认命令" /></ElFormItem></ElCol>
              <ElCol :xs="24" :sm="12"><ElFormItem label="工作目录"><ElInput v-model.trim="row.workingDir" placeholder="/workspace" /></ElFormItem></ElCol>
              <ElCol :xs="24" :sm="12"><ElFormItem label="端口映射"><ElInput v-model="row.ports" placeholder="18000:8000, 15173:5173" /></ElFormItem></ElCol>
              <ElCol :xs="24" :sm="12"><ElFormItem label="数据卷"><ElInput v-model="row.volumes" placeholder="pgdata:/var/lib/postgresql/data" /></ElFormItem></ElCol>
            </ElRow>
            <ElText type="info" size="small">多项用逗号分隔。映射端口会对宿主机网络开放。环境变量值仅保存到服务器 .env 文件。</ElText>
            <ElRow v-for="(v,i) in row.variables" :key="i" :gutter="8" class="variable">
              <ElCol :span="10"><ElInput v-model.trim="v.name" placeholder="变量名" /></ElCol>
              <ElCol :span="12"><ElInput v-model="v.value" type="password" show-password autocomplete="new-password" :placeholder="v.saved ? '留空保留原值' : '变量值'" /></ElCol>
              <ElCol :span="2"><ElButton link type="danger" aria-label="移除变量" :icon="Delete" @click="row.variables.splice(i,1)" /></ElCol>
            </ElRow>
            <ElButton link type="primary" :icon="Plus" @click="row.variables.push({ name: '', value: '', saved: false })">添加环境变量</ElButton>
          </details>
        </ElCard>
        <div v-if="preview" ref="previewBox">
          <strong>compose.yaml 预览</strong>
          <ElInput class="preview" type="textarea" :model-value="preview" :rows="10" readonly aria-label="compose.yaml 预览" />
        </div>
      </ElForm>
    </ElScrollbar>
    <ElAlert v-if="error" :title="error" show-icon type="error" :closable="false" />
    <template #footer>
      <ElSpace wrap>
        <ElButton :disabled="!!pending" @click="visible = false">取消</ElButton>
        <ElButton :loading="pending === 'preview'" :disabled="!canSubmit" @click="submit('preview')">预览配置</ElButton>
        <ElButton type="primary" :loading="pending === 'save'" :disabled="!canSubmit" @click="submit('save')">{{ detail ? '保存修改' : '创建沙箱' }}</ElButton>
      </ElSpace>
    </template>
  </ManagementDialog>
</template>

<style scoped>
.el-form { padding: 2px 8px; }
.service { --el-card-padding: 14px; margin-block: 10px; }
summary { cursor: pointer; color: var(--el-color-primary); padding-block: 6px; }
.variable { margin: 8px 0; }
.preview :deep(textarea) { font-family: monospace; }
</style>
