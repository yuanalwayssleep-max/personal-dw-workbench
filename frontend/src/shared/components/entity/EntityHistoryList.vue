<script setup lang="ts" generic="Id extends string | number">
import { ref, watch } from "vue";
import type { EntityHistoryEntry } from "@/shared/types/api";

const props = withDefaults(
  defineProps<{ entityId: Id; loadHistory: (id: Id) => Promise<EntityHistoryEntry[]>; emptyText?: string }>(),
  {
    emptyText: "当前实体还没有更新记录。",
  },
);

const items = ref<EntityHistoryEntry[]>([]);
const loading = ref(false);
const failed = ref(false);

watch(
  () => props.entityId,
  async (id, _, onCleanup) => {
    let cancelled = false;
    onCleanup(() => {
      cancelled = true;
    });
    loading.value = true;
    failed.value = false;
    items.value = [];
    try {
      const data = await props.loadHistory(id);
      if (!cancelled) items.value = data;
    } catch {
      if (!cancelled) failed.value = true;
    } finally {
      if (!cancelled) loading.value = false;
    }
  },
  { immediate: true },
);
</script>

<template>
  <ElSkeleton v-if="loading" animated />
  <ElAlert
    v-else-if="failed"
    type="error"
    title="加载失败"
    description="暂时无法获取更新记录。"
    :closable="false"
    show-icon
  />
  <ElEmpty v-else-if="!items.length" :description="emptyText" />
  <ElTimeline v-else>
    <ElTimelineItem v-for="item in items" :key="item.id" type="primary">
      <strong>{{ item.title }}</strong>
      <p class="multiline">{{ item.description }}</p>
    </ElTimelineItem>
  </ElTimeline>
</template>
