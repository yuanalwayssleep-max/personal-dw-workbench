/**
 * 【页面名称】登录、注册、用户管理
 * 【页面路径】登录、注册、系统设置->用户管理
 * 【页面业务场景描述】校验账号表单，防止重复提交并把接口错误关联到输入框。
 */
import { nextTick, ref } from "vue";
import { isAxiosError } from "axios";
import type { FormInstance, FormItemRule } from "element-plus";
import type { ApiErrorBody } from "@/shared/http/client";

export const passwordRule: FormItemRule = {
  pattern: /^(?=[\s\S]*[A-Za-z])(?=[\s\S]*[0-9])[\s\S]{8,20}$/u,
  message: "密码需为 8-20 位，且同时包含字母和数字",
};
export const networkError = "网络异常，请稍后重试";

export function useAccountForm() {
  const form = ref<FormInstance>();
  const busy = ref(false);
  const message = ref("");
  const errors = ref<Record<string, string>>({});

  function showError(error: unknown) {
    const response = isAxiosError<ApiErrorBody>(error) ? error.response : undefined;
    const detail = response?.data?.detail;
    if (!response || response.status >= 500 || !detail) {
      message.value = networkError;
    } else if (Array.isArray(detail)) {
      for (const item of detail) {
        const field = item.loc.at(-1);
        const text = item.msg.replace(/^Value error, /, "");
        if (typeof field === "string" && form.value?.getField(field)) errors.value[field] = text;
        else message.value = text;
      }
    } else if (typeof detail === "string") {
      message.value = detail;
    } else if (detail.code === "USERNAME_EXISTS") {
      errors.value.username = detail.message;
    } else if (detail.code === "INVALID_CREDENTIALS" && detail.remaining_attempts !== undefined) {
      message.value = `${detail.message}，还可尝试 ${detail.remaining_attempts} 次`;
    } else {
      message.value = detail.message;
    }
  }

  async function submit(request: () => Promise<void>) {
    if (busy.value || !form.value) return;
    busy.value = true;
    message.value = "";
    errors.value = {};
    await nextTick();
    try {
      if (await form.value?.validate().catch(() => false)) await request();
    } catch (error) {
      showError(error);
    } finally {
      busy.value = false;
      await nextTick();
      form.value?.$el.querySelector(".el-form-item.is-error input")?.focus();
    }
  }

  return { form, busy, errors, message, submit };
}
