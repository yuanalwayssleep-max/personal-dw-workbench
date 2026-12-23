/**
 * 【页面名称】服务器管理
 * 【页面路径】环境管理->服务器管理
 * 【页面业务场景描述】按已保存的服务器或表单当前值测试 SSH 连接，防止重复提交并统一反馈结果。
 */
import { onBeforeUnmount, reactive } from "vue";
import { isRequestTimeout } from "@/shared/http/client";
import { ElMessage } from "element-plus";
import { servers, type ServerConnectionParams } from "@/modules/environment/api/servers";

const fallback = "测试失败，请稍后重试";
const timeout = "连接超时，请检查网络或主机状态";
const failures = new Map([
  ["AUTH_FAILED", "认证失败，请核对账号、密码及服务器是否允许密码登录"],
  ["UNREACHABLE", "连接失败，无法连接主机，请检查 IP 和端口"],
  ["TIMEOUT", timeout],
  ["INVALID_PARAM", "连接失败，请检查主机地址、端口、账号和密码"],
]);

export function useServerConnectionTest() {
  const pending = reactive(new Set<number | "form">());
  const isTesting = (id?: number) => id === undefined ? pending.size > 0 : pending.has(id);
  const clearTests = () => pending.clear();
  onBeforeUnmount(clearTests);

  async function testConnection(input: number | ServerConnectionParams) {
    const key = typeof input === "number" ? input : "form";
    if (pending.has(key)) return;
    pending.add(key);
    try {
      const result = await servers.testConnection(input);
      if (!pending.has(key)) return;
      if (result?.success === true && result.code === "SUCCESS") {
        ElMessage.success("连接成功");
      } else if (result?.code === "INTERNAL" && result.reason === "HOST_KEY_UNVERIFIED") {
        ElMessage.error("SSH 主机身份校验失败，未发送密码。请核对主机指纹和后端 known_hosts 配置");
      } else {
        ElMessage.error(result?.success === false ? failures.get(result.code) ?? fallback : fallback);
      }
    } catch (error) {
      if (!pending.has(key)) return;
      const timedOut = isRequestTimeout(error);
      ElMessage.error(timedOut ? timeout : fallback);
    } finally {
      pending.delete(key);
    }
  }

  return { isTesting, testConnection, clearTests };
}
