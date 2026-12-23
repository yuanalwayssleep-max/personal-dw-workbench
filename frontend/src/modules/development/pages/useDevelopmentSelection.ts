/**
 * 【页面名称】开发任务管理
 * 【页面路径】开发工作台->开发任务管理 /development
 * 【页面业务场景描述】按地址中的任务编号切换会话，列表翻页或筛选时保留当前任务标题。
 */
import { computed, shallowRef, watch, type Ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { useLatestRequest } from '@/shared/composables/useLatestRequest';
import { developmentApi, type DevelopmentTaskRow } from '../api/development';

type TaskTitle = Pick<DevelopmentTaskRow, 'id' | 'name'>;

export function useDevelopmentSelection(rows: Ref<TaskTitle[]>, loading: Ref<boolean>) {
  const route = useRoute();
  const router = useRouter();
  const title = shallowRef<TaskTitle>();
  const request = useLatestRequest();
  const selectedId = computed(() => {
    const id = route.query.task;
    return typeof id === 'string' && id ? id : undefined;
  });
  const selectedName = computed(() => title.value?.id === selectedId.value ? title.value?.name : undefined);

  function choose({ id, name }: TaskTitle) {
    title.value = { id, name };
    return router.replace({ query: { ...route.query, task: id }, hash: route.hash });
  }

  watch([selectedId, rows, loading], async ([id, list, busy]) => {
    request.cancel();
    if (busy || route.name !== 'development_workbench') return;
    if (!id) {
      if (list[0]) await choose(list[0]);
      return;
    }
    const row = list.find(item => item.id === id);
    if (row) {
      title.value = { id, name: row.name };
    } else if (!selectedName.value) {
      // 直达的任务可能在其他页。标题补读与编辑弹窗的请求相互独立。
      const signal = request.start();
      const task = await developmentApi.get(id, signal).catch(() => undefined);
      if (!signal.aborted && task?.id === id && selectedId.value === id) {
        title.value = { id, name: task.name };
      }
    }
  });
  return { selectedId, selectedName, choose };
}
