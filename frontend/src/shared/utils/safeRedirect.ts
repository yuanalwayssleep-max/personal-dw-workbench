/**
 * 【文件说明】校验登录回跳地址。
 * 【上游调用】路由守卫与登录注册页
 * 【模块依赖】调用方注入的 Vue Router
 * 【应用场景】避免跳转至外部地址和循环跳转。
 */
import type { Router } from "vue-router";

// 只接受可识别的站内业务路由，排除协议相对地址、反斜杠和登录页循环回跳。
export function safeRedirect(router: Router, value: unknown) {
  if (typeof value !== "string" || !/^\/(?!\/)/.test(value) || /[\\\u0000-\u001f]/.test(value)) return;
  const target = router.resolve(value);
  if (target.name && !target.meta.public) return target.fullPath;
}
