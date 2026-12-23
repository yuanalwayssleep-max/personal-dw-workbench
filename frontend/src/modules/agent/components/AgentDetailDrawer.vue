<script setup lang="ts">
/**
 * 【页面名称】Agent 架构图
 * 【页面路径】agent管理->Agent 架构图 /agents/architecture
 * 【页面业务场景描述】查看职责、上下游、可用工具和问答路径，沿连线切换节点。
 */
import { computed } from "vue";
import type { AgentArchitecture, ArchitectureNode } from "../api/agentArchitecture";

const props = defineProps<{ node: ArchitectureNode; data: AgentArchitecture }>();
const emit = defineEmits<{ close: []; select: [node: ArchitectureNode] }>();
const related = computed(() => {
  const { edges, nodes } = props.data;
  const id = props.node.id;
  const parent = edges.find(edge => edge.target === id)?.source;
  const children = edges.filter(edge => edge.source === id).map(edge => edge.target);
  return {
    parent: nodes.find(item => item.id === parent),
    children: nodes.filter(item => children.includes(item.id)),
  };
});
</script>

<template>
  <ElDrawer :model-value="true" :title="node.name" size="min(420px, 96vw)" @closed="emit('close')">
    <div class="stack details">
      <ElText class="code" type="info">{{ node.id }}</ElText>
      <p>{{ node.description }}</p>
      <section v-if="related.parent">
        <strong>{{ node.type === 'capability' ? '所属 Agent' : '上级 Agent' }}</strong>
        <ElButton link type="primary" @click="emit('select', related.parent)">{{ related.parent.name }}</ElButton>
      </section>
      <section v-if="related.children.length">
        <strong>{{ node.type === 'master' ? '可派发的 Agent' : '执行能力' }}</strong>
        <ElSpace wrap>
          <ElButton v-for="item in related.children" :key="item.id" type="primary" plain @click="emit('select', item)">
            {{ item.name }}
          </ElButton>
        </ElSpace>
      </section>
      <section>
        <strong>业务场景</strong>
        <ElSpace wrap><ElTag v-for="name in node.scenarios" :key="name" type="info">{{ name }}</ElTag></ElSpace>
      </section>
      <section>
        <strong>关联工具</strong>
        <span>{{ node.tools.join("、") || "无" }}</span>
      </section>
      <section v-if="node.routes.length">
        <strong>智能问答中的可选路径</strong>
        <span v-for="route in node.routes" :key="route">{{ route }}</span>
      </section>
    </div>
  </ElDrawer>
</template>

<style scoped>
.details { line-height: 1.65; overflow-wrap: anywhere; }
.details p { margin: 0; }
.code { font-family: monospace; }
section { display: grid; justify-items: start; gap: 8px; padding-top: 14px; border-top: var(--el-border); }
</style>
