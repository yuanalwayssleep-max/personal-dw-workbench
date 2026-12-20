/**
 * 【文件说明】提供规范、业务口径、指标和笔记接口。
 * 【上游调用】stores/workspace.ts、views/knowledge 下的管理页
 * 【模块依赖】entity.ts、client.ts、@/types/api
 * 【应用场景】导入指标、维护业务口径、查看规范变更记录。
 */

import type { BusinessGlossary, KnowledgeNote, KnowledgeStandard, MetricDefinition } from "@/types/api";
import { getItems } from "./client";
import { entityApi } from "./entity";

/** 规范标准、业务口径和指标定义共用相同的增删改查及历史查询规则。 */
export const standards = entityApi<KnowledgeStandard>("/knowledge-standards");
export const glossaries = entityApi<BusinessGlossary>("/business-glossaries");
export const metrics = entityApi<MetricDefinition>("/metric-definitions");

/** 获取知识笔记列表，工作台会按当前环境范围筛选并保留未绑定环境的笔记。 */
export const listNotes = () => getItems<KnowledgeNote>("/knowledge-notes");
