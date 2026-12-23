<script setup lang="ts">
/**
 * 【页面名称】智能问答
 * 【页面路径】智能问答
 * 【页面业务场景描述】加载登录用户的对话，管理带附件的提问、回复和历史记录。
 */
import DataQaChat from "./DataQaChat.vue";
import { useDataQa } from "./useDataQa";

const { messages, loading, detailError, posting, blocked, question, more, paging,
  uploads, attach, removeUpload, retryUpload, canSend, length, pendingId, load, loadOlder, send } = useDataQa();
</script>

<template>
  <DataQaChat
    v-model="question" :messages="messages" :loading="loading" :error="detailError"
    :posting="posting" :blocked="blocked" :more="more" :paging="paging"
    :uploads="uploads" :can-send="canSend" :length="length"
    @attach="attach" @remove-upload="removeUpload" @retry-upload="retryUpload"
    :pending-id="pendingId" @send="send" @reload="load" @older="loadOlder"
  />
</template>
