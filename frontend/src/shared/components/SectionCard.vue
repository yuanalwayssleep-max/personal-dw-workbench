<script setup lang="ts">
defineProps<{ title: string; subtitle?: string }>();
</script>

<template>
  <ElCard body-class="stack">
    <template #header>
      <ElRow class="toolbar" justify="space-between" align="middle">
        <strong>{{ title }}</strong>
        <slot name="actions" />
      </ElRow>
    </template>
    <ElText v-if="subtitle" type="info">{{ subtitle }}</ElText>
    <slot />
  </ElCard>
</template>
