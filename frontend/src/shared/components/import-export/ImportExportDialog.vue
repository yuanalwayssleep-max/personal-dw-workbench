<script setup lang="ts" generic="T">
/**
 * 【文件说明】提供模板下载、文件预览、确认导入和结果展示。
 * 【上游调用】模型管理和知识库管理页
 * 【模块依赖】useSheetTransfer、Element Plus
 * 【应用场景】导出筛选结果或批量导入 XLSX、CSV 数据。
 */
import ResizableTable from "@/shared/components/ResizableTable.vue";
import type { UploadFile } from "element-plus";
import type { SheetConfig } from "@/shared/types/importExport";
import { useSheetTransfer } from "@/shared/composables/useSheetTransfer";

const props = defineProps<{ sheet: SheetConfig<T>; rows: T[]; reload: () => Promise<void> }>();
const { visible, busy, fileName, error, result, issues, pending, updates, preview, clear, download, prepare, confirm } =
  useSheetTransfer(props.sheet, props.reload);
function selectFile(file: UploadFile) {
  if (file.raw) void prepare(file.raw);
}
function beforeClose(done: () => void) {
  if (!busy.value) done();
}
</script>

<template>
  <ElSpace>
    <ElButton type="primary" plain :disabled="busy !== null" @click="visible = true">导入</ElButton>
    <ElButton type="primary" plain :loading="busy === 'download'" @click="download(rows.map(sheet.cells))">
      下载
    </ElButton>
  </ElSpace>
  <ElDialog
    v-model="visible"
    append-to-body
    :title="'导入' + sheet.name"
    width="min(920px,94vw)"
    :before-close="beforeClose"
    destroy-on-close
    @closed="clear"
  >
    <div class="stack">
      <ElText>{{ sheet.description }}</ElText>
      <ElSpace wrap>
        <strong>模板字段</strong>
        <ElTag v-for="header in sheet.headers" :key="header">{{ header }}</ElTag>
      </ElSpace>
      <ElSpace wrap>
        <ElButton type="primary" plain :disabled="!!busy" :loading="busy === 'download'" @click="download()">
          下载导入模板
        </ElButton>
        <ElUpload
          :auto-upload="false"
          accept=".xlsx,.csv"
          :disabled="!!busy"
          :show-file-list="false"
          @change="selectFile"
        >
          <ElButton type="primary" :loading="busy === 'parse'" :disabled="!!busy">选择导入文件</ElButton>
        </ElUpload>
      </ElSpace>
      <template v-if="fileName">
        <strong>{{ result ? "失败行重试" : "导入确认" }} · {{ fileName }}</strong>
        <ElSpace wrap>
          <ElTag>{{ result ? "待重试" : "待导入" }} {{ pending.length }} 条</ElTag>
          <ElTag type="success">新增 {{ pending.length - updates }} 条</ElTag>
          <ElTag type="warning">更新 {{ updates }} 条</ElTag>
          <ElTag v-if="!result" type="danger">失败 {{ issues.length }} 条</ElTag>
        </ElSpace>
        <ResizableTable :data="preview" aria-label="导入预览" stripe>
          <ElTableColumn prop="rowNo" label="行号" width="74" />
          <ElTableColumn
            v-for="i in sheet.previewIndexes"
            :key="i"
            :label="sheet.headers[i]"
            min-width="118"
            show-overflow-tooltip
          >
            <template #default="{ row }">{{ row.cells[i] }}</template>
          </ElTableColumn>
          <ElTableColumn prop="action" label="操作类型" width="100" />
        </ResizableTable>
        <ElText v-if="pending.length > preview.length" type="info">
          仅预览前 {{ preview.length }} 条，确认后将处理全部待提交行。
        </ElText>
      </template>
      <ElAlert v-if="error" :title="error" type="error" :closable="false" show-icon />
      <ElAlert
        v-if="result"
        :title="result"
        :type="issues.length ? 'warning' : 'success'"
        :closable="false"
        show-icon
      />
      <template v-if="issues.length">
        <strong>导入失败明细</strong>
        <ResizableTable :data="issues" aria-label="导入失败明细" max-height="280">
          <ElTableColumn prop="rowNo" label="行号" width="74" />
          <ElTableColumn label="数据">
            <template #default="{ row }">{{ row.label || "-" }}</template>
          </ElTableColumn>
          <ElTableColumn prop="reason" label="失败原因" min-width="160" />
        </ResizableTable>
      </template>
    </div>
    <template v-if="fileName" #footer>
      <ElButton :disabled="!!busy" @click="clear">取消本次解析</ElButton>
      <ElButton type="primary" :loading="busy === 'save'" :disabled="!!busy || !pending.length" @click="confirm">
        {{ result ? "重试失败行" : "确认导入" }}
      </ElButton>
    </template>
  </ElDialog>
</template>
