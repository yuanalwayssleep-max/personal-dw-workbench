import { onMounted, onUnmounted, ref } from "vue";

export function useCompactScreen() {
  const query = window.matchMedia("(width < 768px)");
  const compact = ref(query.matches);
  function updateWidth() {
    compact.value = query.matches;
  }
  onMounted(() => query.addEventListener("change", updateWidth));
  onUnmounted(() => query.removeEventListener("change", updateWidth));
  return compact;
}
