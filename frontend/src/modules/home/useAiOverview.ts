/**
 * 【页面名称】首页 AI 交互概览
 * 【页面路径】首页 /home
 * 【页面业务场景描述】按选定周期加载个人指标，切换周期或离页后丢弃旧响应。
 */
import { ref, shallowRef, watch } from "vue";
import { useLatestRequest } from "@/shared/composables/useLatestRequest";
import { isRequestCanceled, requestErrorMessage } from "@/shared/http/client";
import { fetchAiOverview, type AiOverview, type Period } from "./aiOverview";

export function useAiOverview() {
  const period = ref<Period>("7d");
  const overview = shallowRef<AiOverview>();
  const error = ref("");
  const loading = ref(false);
  const latest = useLatestRequest();

  async function refresh() {
    const selected = period.value;
    const signal = latest.start();
    const valid = () => !signal.aborted && period.value === selected;
    loading.value = true;
    error.value = "";
    if (overview.value?.metadata.period !== selected) overview.value = undefined;
    try {
      const result = await fetchAiOverview(selected, signal);
      if (valid()) overview.value = result;
    } catch (cause) {
      if (valid() && !isRequestCanceled(cause)) {
        error.value = requestErrorMessage(cause, "AI 交互概览加载失败");
      }
    } finally {
      if (valid()) loading.value = false;
    }
  }

  watch(period, refresh, { immediate: true });
  return { period, overview, error, loading, refresh };
}
