/**
 * 【文件说明】校验标准响应并保留业务错误码。
 * 【上游调用】HTTP 客户端和兼容旧版接口的模块
 * 【模块依赖】ApiResponse
 * 【应用场景】区分 HTTP 成功、业务失败、空结果和协议异常。
 */
import type { ApiResponse } from "@/shared/types/api";

export class ApiBusinessError extends Error {
  constructor(readonly code: number, message: string) {
    super(message || "请求未成功，请稍后重试");
    this.name = "ApiBusinessError";
  }
}

export function unwrap<T>(body: ApiResponse<T>): T {
  if (!body || typeof body.code !== "number") throw new Error("接口响应格式异常");
  if (body.code !== 0) throw new ApiBusinessError(body.code, body.message);
  if (!("data" in body)) throw new Error("接口响应缺少数据");
  return body.data;
}

// 仅用于明确兼容直接返回对象的旧接口，标准接口不能静默接受无 code 响应。
export function unwrapCompatible<T extends object>(body: T | ApiResponse<T>): T {
  if (!body || typeof body !== "object") throw new Error("接口响应格式异常");
  return "code" in body ? unwrap(body as ApiResponse<T>) : body;
}
