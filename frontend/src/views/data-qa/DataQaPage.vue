<script setup lang="ts">
/**
 * 【页面名称】智能问答
 * 【页面路径】智能问答
 * 【页面业务场景描述】在工作室内向智能助手提问，查找、继续和管理自己的历史会话。
 */
import { nextTick, ref } from "vue";
import ListDetailLayout from "@/components/list-detail/ListDetailLayout.vue";
import type { Conversation } from "@/types/dataQa";
import DataQaChat from "./DataQaChat.vue";
import DataQaConversationList from "./DataQaConversationList.vue";
import { useDataQa } from "./useDataQa";

const drawerOpen = ref(false);
const qa = useDataQa();
const { conversations, searchText, keyword, listLoading, listError, active, messages, loading,
  detailError, posting, blocked, question } = qa;
const chat = ref<InstanceType<typeof DataQaChat>>();

function selectConversation(row: Conversation) {
  drawerOpen.value = false;
  if (row.id !== active.value?.id) void qa.select(row);
}

async function newConversation() {
  drawerOpen.value = false;
  qa.reset();
  await nextTick();
  chat.value?.focus();
}
</script>

<template>
  <ListDetailLayout v-model:drawer-open="drawerOpen" list-title="会话列表">
    <template #list>
      <DataQaConversationList
        v-model="searchText" :rows="conversations" :selected-id="active?.id" :filtered="!!keyword"
        :loading="listLoading" :error="listError" :rename="qa.rename"
        @search="qa.search" @reload="qa.loadList" @create="newConversation" @remove="qa.remove"
        @select="selectConversation"
      />
    </template>
    <DataQaChat
      ref="chat" v-model="question" :title="active?.title ?? '新对话'" :messages="messages"
      :loading="loading" :error="detailError" :posting="posting" :blocked="blocked"
      @send="qa.send" @reload="active && qa.select(active, true)"
    />
  </ListDetailLayout>
</template>
