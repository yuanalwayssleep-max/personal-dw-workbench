/**
 * 【文件说明】提供规范、业务口径、指标接口。
 * 【上游调用】知识库管理页、knowledgeImportExport.ts
 * 【模块依赖】entity.ts、client.ts、@/types/api
 * 【应用场景】导入指标、维护业务口径、查看规范变更记录。
 */

import type { BusinessGlossary, KnowledgeStandard, MetricDefinition } from "@/modules/knowledge/types";
import { entityApi } from "@/shared/http/entity";

/** 规范标准、业务口径和指标定义共用相同的增删改查及历史查询规则。 */
export const standards = entityApi<KnowledgeStandard>("/knowledge-standards");
export const glossaries = entityApi<BusinessGlossary>("/business-glossaries");
export const metrics = entityApi<MetricDefinition>("/metric-definitions");
