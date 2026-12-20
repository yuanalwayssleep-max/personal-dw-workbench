/**
 * 【文件说明】获取工作台首页的汇总数据。
 * 【上游调用】stores/workspace.ts
 * 【模块依赖】client.ts、@/types/api
 * 【应用场景】加载首页时展示待处理问题、最近的 SQL 和笔记。
 */

import type { DashboardHomeData } from "@/types/api";
import { apiGet } from "./client";

/** 获取工作台摘要，包含当前环境、最近的 SQL 资产、待处理问题和最近的笔记。 */
export const getDashboard = () => apiGet<DashboardHomeData>("/dashboard/home");
