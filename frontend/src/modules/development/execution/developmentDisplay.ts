/**
 * 【页面名称】开发任务管理
 * 【页面路径】开发工作台->开发任务管理 /development
 * 【页面业务场景描述】统一展示任务、开发子流程及执行记录，对输出中的常见凭据做二次遮盖。
 */
import type { DevelopmentStatus } from '@/modules/development/api/development';
import type { NodeStatus } from '@/modules/development/api/developmentWorkspace';
import type { FlowResult, FlowStatus, FlowStep, FlowType } from '@/modules/development/api/developmentSubStages';

export const statusText: Record<DevelopmentStatus, string> = {
  pending: '待执行', running: '执行中', completed: '已完成', failed: '失败', blocked: '待补充', cancelled: '已取消',
};
export function errorText(error: unknown) { return error instanceof Error ? error.message : '请求失败，请重试'; }
export function date(value: string | null) { return value ? new Date(value).toLocaleString('zh-CN') : '—'; }
export function tag(status: DevelopmentStatus) {
  return status === 'completed' ? 'success' : status === 'failed' ? 'danger' : status === 'running' ? 'primary' : 'info';
}

export const NODE_STATUS_COLOR: Record<NodeStatus, string> = {
  SUCCESS: 'var(--el-color-primary)',
  RUNNING: '#2563eb',
  FAILED: 'var(--el-color-danger)',
  NOT_STARTED: 'var(--el-text-color-secondary)',
};
export const nodeLabel = { SUCCESS: '成功', RUNNING: '进行中', FAILED: '失败', NOT_STARTED: '未开始' };

export const flowNames: Record<FlowType, string> = {
  DEV_PREPARE: '沙箱准备', CODING: '代码开发', SELF_CHECK: '开发联调',
};

// 历史任务会保留创建时的名称，按稳定的子流程编号显示当前文案。
export function flowName(id: string | number, fallback: string) {
  return Object.hasOwn(flowNames, id) ? flowNames[id as FlowType] : fallback;
}

export const flowLabel: Record<FlowStatus, string> = {
  PENDING: '待执行', RUNNING: '执行中', SUCCESS: '成功', FAILED: '失败', TIMEOUT: '超时',
};
export function flowTag(status: FlowStatus) {
  if (status === 'SUCCESS') return 'success';
  if (status === 'FAILED' || status === 'TIMEOUT') return 'danger';
  return status === 'RUNNING' ? 'primary' : 'info';
}
export function stepDuration(step: FlowStep) {
  if (step.status === 'PENDING') return '—';
  const end = step.endTime ? Date.parse(step.endTime) : step.status === 'RUNNING' ? Date.now() : NaN;
  const ms = step.status === 'RUNNING' && step.startTime
    ? end - Date.parse(step.startTime) : step.durationMs ?? (end - Date.parse(step.startTime ?? ''));
  if (!Number.isFinite(ms) || ms < 0) return '—';
  if (ms < 1000) return ms + ' ms';
  if (ms < 60000) return (ms / 1000).toFixed(1) + ' 秒';
  return Math.floor(ms / 60000) + ' 分 ' + Math.floor(ms / 1000 % 60) + ' 秒';
}

export function flowOutput(type: FlowType, result: FlowResult) {
  const { configInfo, diffSummary, selfCheck } = result;
  if (type === 'DEV_PREPARE') {
    if (typeof configInfo === 'string') return configInfo;
    return [
      ['服务器校验', configInfo?.serverCheck], ['数据库校验', configInfo?.databaseCheck],
      ['工作区', configInfo?.workspacePath], ['分支', configInfo?.branch],
      ['最新提交号', configInfo?.commitId || result.commitId], ['依赖安装', configInfo?.dependencies],
    ].filter(([, value]) => value).map(([name, value]) => `${name}  ${value}`).join('\n');
  }
  if (type === 'CODING') {
    if (!Array.isArray(diffSummary)) return diffSummary || '';
    return diffSummary.map(({ path, additions, deletions }) =>
      additions == null || deletions == null ? `${path}  （二进制文件）` : `${path}  +${additions}  -${deletions}`
    ).join('\n');
  }
  if (!selfCheck || typeof selfCheck === 'string') return selfCheck || '';
  const list = (items: string[]) => items.length ? items.map(item => '• ' + item).join('\n') : '无';
  return [
    '自测结论  ' + selfCheck.conclusion,
    '改动项覆盖清单\n' + list(selfCheck.coverage),
    '未通过项及原因\n' + list(selfCheck.failedItems),
  ].join('\n\n');
}

export function outputText(value: unknown) {
  const text = typeof value === 'string' ? value : JSON.stringify(value ?? '', null, 2);
  return text
    .replace(/(:\/\/[^/\s:@]+:)[^@\s/]+@/g, '$1***@')
    .replace(/(Bearer\s+)[^\s"',]+/gi, '$1***')
    .replace(/((?:password|passwd|pwd|token|secret|api[_-]?key|密码|口令)["']?\s*[:=]\s*)("[^"\n]*"|'[^'\n]*'|[^\s,;]+)/gi, '$1***');
}
