<script setup lang="ts">
/**
 * 【页面名称】提示词管理
 * 【页面路径】系统设置->提示词管理 /settings/prompts
 * 【页面业务场景描述】按编号升序分页查看系统提示词，打开新增和编辑弹窗，确认后删除提示词。
 */
import ResizableTable from "@/shared/components/ResizableTable.vue";
import ManagementPagination from "@/shared/components/entity/ManagementPagination.vue";
import { usePagedQuery } from "@/shared/composables/usePagedQuery";
import { computed, onBeforeUnmount, ref } from "vue";
import { ElMessage, ElTableColumn } from "element-plus";
import { Refresh } from "@element-plus/icons-vue";
import { promptApi, type PromptRecord } from "@/modules/system/api/prompt";
import SectionCard from "@/shared/components/SectionCard.vue";
import { useCompactScreen } from "@/shared/composables/useCompactScreen";
import { confirmDelete } from "@/shared/utils/confirmDelete";
import PromptDialog from "./PromptDialog.vue";

const Column = ElTableColumn<PromptRecord>;
const compact = useCompactScreen();
const { rows, page, pageSize, total, loading, error: loadError, loadPage } = usePagedQuery<PromptRecord, null>({
  initial: () => null,
  normalize: () => null,
  query: async (_, page, size, signal) => {
    const { records, total } = await promptApi.list(page, size, signal);
    return { list: records, total };
  },
  message: () => "提示词加载失败，请重试",
});
const deleting = ref(false);
const busy = computed(() => loading.value || deleting.value);
const editor = ref<{ row?: PromptRecord }>();
let disposed = false;
const dateTime = new Intl.DateTimeFormat("zh-CN", {
  year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false,
});
function formatTime(value: string) {
  return dateTime.format(new Date(value));
}

function saved() {
  // 编号递增，新增后定位到新记录所在的末页，编辑后保留当前页。
  const target = editor.value?.row ? page.value : Math.ceil((total.value + 1) / pageSize);
  editor.value = undefined;
  ElMessage.success("保存成功");
  void loadPage(target);
}

async function remove(row: PromptRecord) {
  if (busy.value) return;
  deleting.value = true;
  try {
    if (!await confirmDelete("确认删除该提示词？删除后不可恢复") || disposed) return;
    await promptApi.remove(row.id);
    ElMessage.success("删除成功");
    const target = rows.value.length === 1 && page.value > 1 ? page.value - 1 : page.value;
    await loadPage(target);
  } catch {
    ElMessage.error("删除失败，请重试");
  } finally {
    deleting.value = false;
  }
}

onBeforeUnmount(() => { disposed = true; });
</script>

<template>
  <div class="stack">
    <SectionCard title="提示词列表">
      <template #actions>
        <ElSpace>
          <ElButton :icon="Refresh" aria-label="刷新" title="刷新" :disabled="busy" @click="loadPage(page)" />
          <ElButton type="primary" :disabled="busy" @click="editor = {}">新增提示词</ElButton>
        </ElSpace>
      </template>
      <ElAlert v-if="loadError" :title="loadError" type="error" show-icon :closable="false">
        <ElButton link type="primary" @click="loadPage(page)">重试</ElButton>
      </ElAlert>
      <template v-else>
        <ResizableTable v-loading="loading" :data="rows" row-key="id" stripe empty-text="暂无提示词">
          <template v-if="!compact">
            <Column prop="id" label="提示词编号" width="112" show-overflow-tooltip />
            <Column prop="catL1Name" label="一级分类" min-width="110" show-overflow-tooltip />
            <Column prop="catL2Name" label="二级分类" min-width="132" show-overflow-tooltip />
          </template>
          <Column :label="compact ? '提示词信息' : '提示词内容'" :min-width="compact ? 150 : 190">
            <template #default="{ row }">
              <template v-if="compact">
                <strong>#{{ row.id }} {{ row.catL1Name }} · {{ row.catL2Name }}</strong>
              </template>
              <ElTooltip placement="top" :show-after="250">
                <template #content>
                  <ElScrollbar max-height="40vh">
                    <div class="multiline prompt-content">{{ row.content }}</div>
                  </ElScrollbar>
                </template>
                <ElText tag="div" truncated>{{ row.content }}</ElText>
              </ElTooltip>
              <template v-if="compact">
                <div>创建人 {{ row.createBy }}</div>
                <div><ElText size="small" type="info">创建 {{ formatTime(row.createTime) }}</ElText></div>
                <div><ElText size="small" type="info">修改 {{ formatTime(row.updateTime) }}</ElText></div>
              </template>
            </template>
          </Column>
          <template v-if="!compact">
            <Column label="创建时间" width="184">
              <template #default="{ row }">{{ formatTime(row.createTime) }}</template>
            </Column>
            <Column label="修改时间" width="184">
              <template #default="{ row }">{{ formatTime(row.updateTime) }}</template>
            </Column>
            <Column prop="createBy" label="创建人" min-width="94" show-overflow-tooltip />
          </template>
          <Column label="操作" :resizable="false" :width="compact ? 64 : 116" fixed="right">
            <template #default="{ row }">
              <ElSpace :direction="compact ? 'vertical' : 'horizontal'">
                <ElButton link type="primary" :disabled="busy" @click="editor = { row }">编辑</ElButton>
                <ElButton link type="danger" :disabled="busy" @click="remove(row)">删除</ElButton>
              </ElSpace>
            </template>
          </Column>
        </ResizableTable>
        <ElRow class="toolbar" align="middle" justify="space-between">
          <ElText>共 {{ total }} 条</ElText>
          <ManagementPagination :page="page" :page-size="pageSize" :total="total"
            :disabled="busy" @change="loadPage" />
        </ElRow>
      </template>
    </SectionCard>
    <PromptDialog v-if="editor" :row="editor.row" @saved="saved" @close="editor = undefined" />
  </div>
</template>

<style scoped>
.prompt-content { max-width: min(520px, 75vw); }
.workbench--compact .el-card { --el-card-padding: 10px; }
.workbench--compact .el-table :deep(.cell) { overflow-wrap: anywhere; }
</style>
