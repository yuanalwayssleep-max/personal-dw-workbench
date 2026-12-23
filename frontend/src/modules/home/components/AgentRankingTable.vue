<script setup lang="ts">
/**
 * 【页面名称】Agent 使用排行
 * 【页面路径】首页 /home
 * 【页面业务场景描述】比较各 Agent 的参与消息数、启动次数、模型调用及失败次数和 Token 消耗。
 */
import ResizableTable from "@/shared/components/ResizableTable.vue";
import { computed, ref } from "vue";
import { SortDown, SortUp } from "@element-plus/icons-vue";
import SectionCard from "@/shared/components/SectionCard.vue";
import AiMetricLabel from "./AiMetricLabel.vue";
import { useCompactScreen } from "@/shared/composables/useCompactScreen";
import type { AgentUsage } from "../aiOverview";

const props = defineProps<{ rows: AgentUsage[]; beforeCollection: boolean }>();
const compact = useCompactScreen();
const emptyText = computed(() => props.beforeCollection ? "本时段尚未开始采集" : "本时段暂无 Agent 执行记录");
const columns = [
  { prop: "participating_turns", label: "参与消息数", minWidth: 144,
    hint: "agent参与的消息数" },
  { prop: "run_count", label: "agent启动次数", minWidth: 152,
    hint: "agent一共启动了多少次。比如处理你的一条消息时启动了 3 次，就算 3 次。" },
  { prop: "model_calls", label: "大模型调用次数", minWidth: 164,
    hint: "agent一共请求了多少次大模型。失败和重试也算。" },
  { prop: "failed_model_calls", label: "模型调用失败次数", minWidth: 184,
    hint: "Agent 请求大模型时，因为超时、网络中断或接口报错而失败的次数。重试成功，之前的失败也算。" },
  { prop: "input_tokens", label: "输入 Token", minWidth: 140,
    hint: "这个 Agent 发给大模型的内容一共用了多少 Token，包括你的问题、历史消息和提示词。" },
  { prop: "output_tokens", label: "输出 Token", minWidth: 140,
    hint: "大模型为这个 Agent 生成的内容一共用了多少 Token。" },
] as const;
type Sort = { prop: typeof columns[number]["prop"]; order: "descending" | "ascending" };
const initial: Sort = { prop: "participating_turns", order: "descending" };
const sort = ref({ ...initial });
const descending = computed(() => sort.value.order === "descending");
function metricClass(prop: Sort["prop"], value: number | null) {
  return prop === "failed_model_calls" && value !== null && value > 0 ? "failed-calls" : undefined;
}
function changeSort({ prop, order }: { prop: string | null; order: Sort["order"] | null }) {
  const column = columns.find(item => item.prop === prop);
  sort.value = column && order ? { prop: column.prop, order } : initial;
}
const ordered = computed(() => {
  const { prop, order } = sort.value;
  return [...props.rows].sort((a, b) => {
    const left = a[prop], right = b[prop];
    // 未知用量始终排在已知数据之后，避免降序时把缺失用量当作最高消耗。
    if (left === null || right === null) return Number(left === null) - Number(right === null);
    return order === "descending" ? right - left : left - right;
  });
});
</script>

<template>
  <SectionCard title="Agent 使用排行">
    <ElEmpty v-if="!ordered.length" class="ranking-empty" :description="emptyText" :image-size="54" />
    <template v-else-if="compact">
      <ElRow align="middle" class="toolbar">
        <ElSelect v-model="sort.prop" class="sort-by" aria-label="排序指标">
          <ElOption v-for="column in columns" :key="column.prop" :value="column.prop" :label="column.label" />
        </ElSelect>
        <ElButton :icon="descending ? SortDown : SortUp" @click="sort.order = descending ? 'ascending' : 'descending'">
          {{ descending ? "降序" : "升序" }}
        </ElButton>
      </ElRow>
      <article v-for="row in ordered" :key="row.agent_code" class="agent">
        <strong>{{ row.agent_name }}</strong>
        <dl>
          <div v-for="column in columns" :key="column.prop">
            <dt><AiMetricLabel :hint="column.hint">{{ column.label }}</AiMetricLabel></dt>
            <dd :class="metricClass(column.prop, row[column.prop])">
              {{ row[column.prop]?.toLocaleString('zh-CN') ?? "—" }}
            </dd>
          </div>
        </dl>
      </article>
    </template>
    <ResizableTable
      disable-resize
      v-else :data="ordered" row-key="agent_code" :default-sort="sort"
      max-height="clamp(108px, 50dvh - 176px, 440px)"
      @sort-change="changeSort"
    >
      <ElTableColumn label="Agent 名称" prop="agent_name" min-width="132" fixed />
      <ElTableColumn
        v-for="column in columns" :key="column.prop" :prop="column.prop" :label="column.label"
        :min-width="column.minWidth"
        align="right" sortable="custom" :sort-orders="['descending', 'ascending']"
      >
        <template #header>
          <AiMetricLabel :hint="column.hint">{{ column.label }}</AiMetricLabel>
        </template>
        <template #default="{ row }">
          <span :class="metricClass(column.prop, row[column.prop])">
            {{ row[column.prop]?.toLocaleString('zh-CN') ?? "—" }}
          </span>
        </template>
      </ElTableColumn>
    </ResizableTable>
  </SectionCard>
</template>

<style scoped>
.ranking-empty { --el-empty-padding: 12px 0; }
.el-table :deep(.el-table__cell) { padding-block: clamp(3px, 2dvh - 10px, 8px); }
.el-table :deep(th.is-sortable .cell) {
  white-space: nowrap;
  padding-inline: 6px;
}
@container (max-width: 1000px) {
  .el-table :deep(.cell) { padding-inline: 8px; }
}
.failed-calls { color: var(--el-color-danger-dark-2); font-weight: 600; }
.sort-by { flex: 1; min-width: min(100%, 160px); }
.agent { border-top: 1px solid var(--el-border-color-light); padding-top: 12px; }
.agent dl { display: grid; grid-template-columns: repeat(auto-fit, minmax(122px, 1fr)); gap: 10px; margin: 10px 0 0; }
.agent dt { font-size: var(--el-font-size-small); color: var(--el-text-color-regular); }
.agent dd { margin: 3px 0 0; font-weight: 600; overflow-wrap: anywhere; }
</style>
