<script setup lang="ts">
withDefaults(
  defineProps<{
    disabled?: boolean;
    loading?: boolean;
    submitText?: string;
    loadingText?: string;
    onSubmit: () => Promise<void> | void;
  }>(),
  {
    disabled: false,
    loading: false,
    submitText: "提交",
    loadingText: "提交中...",
  },
);
</script>

<template>
  <div>
    <ElButton type="primary" :disabled="disabled" :loading="loading" @click="onSubmit()">
      {{ loading ? loadingText : submitText }}
    </ElButton>
  </div>
</template>
