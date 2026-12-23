<script setup lang="ts">
/**
 * 【页面名称】开发任务管理
 * 【页面路径】开发工作台->开发任务管理 /development
 * 【页面业务场景描述】在测试验证和上线发布的执行记录中查看实际使用的提示词模板和完整提交内容。
 */
import type { DevelopmentAttempt } from '@/modules/development/api/development';

defineProps<{ snapshot: NonNullable<DevelopmentAttempt['prompt_snapshot']> }>();
</script>

<template>
  <ElCollapse>
    <ElCollapseItem :title="`本轮提示词快照（${snapshot.source === 'custom' ? '自定义' : '默认'}）`" name="prompt-snapshot">
      <ElText type="info">节点提示词</ElText>
      <pre class="development-log">{{ snapshot.template }}</pre>
      <ElText type="info">本轮提交给执行节点的提示词</ElText>
      <pre class="development-log">{{ snapshot.rendered }}</pre>
    </ElCollapseItem>
  </ElCollapse>
</template>
