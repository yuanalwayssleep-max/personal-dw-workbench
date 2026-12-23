<script setup lang="ts">
/**
 * 【文件说明】表单弹窗统一禁止遮罩误关，提交时锁定退出操作。
 * 【上游调用】公共管理页表单与详情、仓库、提示词、容器和沙箱编辑表单
 * 【模块依赖】Element Plus
 * 【应用场景】保留各表单标题、宽度、内容和底部操作。
 */
const visible = defineModel<boolean>({ required: true });
defineProps<{ saving: boolean }>();
</script>

<template>
  <ElDialog v-model="visible" :close-on-click-modal="false" :show-close="!saving" :close-on-press-escape="!saving">
    <slot />
    <template v-if="$slots.footer" #footer><slot name="footer" /></template>
  </ElDialog>
</template>
