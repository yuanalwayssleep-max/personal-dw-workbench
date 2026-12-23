<script setup lang="ts">
/**
 * 【文件说明】提供可清空的列表筛选下拉框。
 * 【上游调用】EntityManagementPage.vue
 * 【模块依赖】Element Plus
 * 【应用场景】用空字符串表示不限筛选范围。
 */
const value = defineModel<string>({ required: true });
defineProps<{ placeholder: string; options: string[] }>();
</script>
<template>
  <ElSelect v-model="value" :placeholder="placeholder" clearable value-on-clear="">
    <ElOption v-for="item in options" :key="item" :label="item" :value="item" />
  </ElSelect>
</template>
