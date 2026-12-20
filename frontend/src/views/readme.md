# 页面索引

账号入口由[路由守卫](../router/index.ts)控制。业务页面见[业务路由](../router/routes.ts)与[侧边栏](../layouts/AppShell.vue)。用户管理仅管理员可见。

| 页面名称 | 页面路径 | 路由地址 | 源码 |
| --- | --- | --- | --- |
| 登录 | `登录` | `/login` | [LoginPage.vue](auth/LoginPage.vue) |
| 注册 | `注册` | `/register` | [RegisterPage.vue](auth/RegisterPage.vue) |
| 忘记密码 | `忘记密码` | `/forgot-password` | [ForgotPasswordPage.vue](auth/ForgotPasswordPage.vue) |
| 工作台 | `工作台` | `/home` | [WorkbenchPage.vue](home/WorkbenchPage.vue) |
| 智能问答 | `智能问答` | `/data-qa` | [DataQaPage.vue](data-qa/DataQaPage.vue) |
| 需求分析 | `需求分析` | `/requirements` | [RequirementAnalysisPage.vue](requirement/RequirementAnalysisPage.vue) |
| 模型管理 | `模型开发->模型管理` | `/modeling/models` | [ModelManagementPage.vue](modeling/ModelManagementPage.vue) |
| SQL管理 | `模型开发->SQL管理` | `/modeling/sql` | [SqlManagementPage.vue](modeling/SqlManagementPage.vue) |
| 任务配置 | `任务调度->任务配置` | `/scheduling/tasks` | [TaskConfigManagementPage.vue](scheduling/TaskConfigManagementPage.vue) |
| 定时任务 | `任务调度->定时任务` | `/scheduling/cron-jobs` | [CronJobManagementPage.vue](scheduling/CronJobManagementPage.vue) |
| 问题卡片 | `问题溯源->问题卡片` | `/incidents` | [IncidentCardsPage.vue](incidents/IncidentCardsPage.vue) |
| 回溯时间线 | `问题溯源->回溯时间线` | `/incidents/timeline` | [IncidentTimelinePage.vue](incidents/IncidentTimelinePage.vue) |
| 规范标准 | `知识库->规范标准` | `/knowledge/standards` | [DataStandardPage.vue](knowledge/DataStandardPage.vue) |
| 业务口径 | `知识库->业务口径` | `/knowledge/glossaries` | [BusinessGlossaryPage.vue](knowledge/BusinessGlossaryPage.vue) |
| 指标体系 | `知识库->指标体系` | `/knowledge/metrics` | [MetricDefinitionPage.vue](knowledge/MetricDefinitionPage.vue) |
| 代码仓库知识库 | `知识库->代码仓库知识库` | `/knowledge/code-repos` | [CodeRepoManagementPage.vue](knowledge/CodeRepoManagementPage.vue) |
| 公司管理 | `系统设置->公司管理` | `/settings/companies` | [CompanyManagementPage.vue](settings/CompanyManagementPage.vue) |
| 环境管理 | `系统设置->环境管理` | `/settings/environments` | [EnvironmentManagementPage.vue](settings/EnvironmentManagementPage.vue) |
| 项目管理 | `系统设置->项目管理` | `/settings/projects` | [ProjectManagementPage.vue](settings/ProjectManagementPage.vue) |
| 用户管理 | `系统设置->用户管理` | `/admin/users` | [UserManagementPage.vue](admin/UserManagementPage.vue) |

## 智能问答与需求分析共用列表

[会话列表](data-qa/DataQaConversationList.vue)和[需求列表](requirement/RequirementList.vue)共用[双栏布局](../components/list-detail/ListDetailLayout.vue)、[搜索和新建区域](../components/list-detail/SidebarList.vue)与[列表行](../components/list-detail/SidebarListItem.vue)。会话按更新时间倒序排列，列表仅显示名称，回车或点击搜索时查询。需求保留分类、分页和输入时搜索。

## 需求分析文档流程

[需求分析页](requirement/RequirementAnalysisPage.vue)协调需求选择、草稿保护和版本冲突处理。[流程组合函数](requirement/useRequirementWorkflow.ts)通过[需求接口](../api/requirements.ts)保存草稿、提交提示词、跟踪自动设计进度并处理节点确认。

- [需求列表](requirement/RequirementList.vue)使用[分类查询](requirement/useRequirementList.ts)搜索和分页展示需求。[新建弹窗](requirement/RequirementCreateDialog.vue)按当前项目和分类初始化表单。
- [阶段导航](requirement/RequirementStageNavigation.vue)展示需求提出、产品设计、技术方案和验收标准四个阶段的进度与可用操作。
- [章节编辑器](requirement/RequirementDocumentEditor.vue)在编辑和 [Markdown 预览](requirement/RequirementDocumentPreview.vue)之间切换。[文档工具](requirement/requirementDocument.ts)负责拼接、复制和导出正文。

## 任务调度

[任务配置](scheduling/TaskConfigDialog.vue) 管理 PostgreSQL 查询和 HTTP GET 请求。[定时任务](scheduling/CronJobDialog.vue) 为启用的任务设置六段 cron。两个页面共用[调度列表](scheduling/ScheduledTaskTable.vue)和[表单弹窗](scheduling/ScheduledTaskDialog.vue)，通过 [useScheduledTasks](scheduling/useScheduledTasks.ts) 处理服务端分页、启停与最近执行结果刷新。实际执行由后端调度器负责。

## 暂未接入路由和菜单的页面

- [模型概览](modeling/ModelOverviewPage.vue) 汇总模型分布、最近更新和待处理模型。

## 新增表单和表格管理页

模型管理、系统设置和知识库共用 [SchemaManagementPage](../components/entity/SchemaManagementPage.vue)。它将 [EntitySchema](../types/entitySchema.ts) 中的字段转换为 [EntityManagementPage](../components/entity/EntityManagementPage.vue) 所需的配置，后者负责查询、分页、新建、编辑、详情、历史和删除。各页面保留独立路由。

```vue
<template>
  <SchemaManagementPage :page="page" />
</template>
```

| 配置项 | 用途 |
| --- | --- |
| `rows`、`rowKey`、`updatedAt` | 读取最新列表，指定唯一标识和修改时间 |
| `fields` | 按表单顺序声明字段，配置标签、初始值、必填项和动态选项 |
| `filters`、`columns` | 按显示顺序列出字段名，特殊查询或计算列可直接传入配置对象 |
| `read`、`display` | 字段默认按同名属性回显。用 `read` 转换源数据，用 `display` 指定列表和筛选显示值 |
| `unique`、`validate` | 每组键联合查重并排除当前记录，额外规则写入 `validate` |
| `api`、`payload` | 提供增删改和历史接口，用 `payload` 将表单转换为提交参数 |
| `titleKey`、`deleteMessage`、`deleteBlocked` | 指定删除确认中显示的名称，可定制提示及禁止删除的原因 |
| `sheet` | 可选。提供导入导出配置，导出所有符合已提交查询条件的记录 |

- [公司管理](settings/CompanyManagementPage.vue) 示范网络方式多值筛选、单选回显和更名。
- [项目管理](settings/ProjectManagementPage.vue) 和[环境管理](settings/EnvironmentManagementPage.vue) 示范多选联动、计算列和接口参数转换。
- [业务口径](knowledge/BusinessGlossaryPage.vue) 等知识库页面通过 [useKnowledgeConfig](knowledge/useKnowledgeConfig.ts) 复用通用范围和时间戳规则。隐藏字段保留已有值，新建时读取 `initial`。
- [代码仓库知识库](knowledge/CodeRepoManagementPage.vue) 使用 SectionCard 和[仓库登记弹窗](knowledge/CodeRepoDialog.vue)，由 [useCodeRepos](knowledge/useCodeRepos.ts) 处理服务端分页与手动同步后的状态轮询。仓库登记全局生效。
- [模型管理](modeling/ModelManagementPage.vue) 通过 `#list-summary` 在查询区上方展示全部模型的概览，筛选只影响列表和导出结果。公司和项目联动共用 [useCompanyFields](../composables/useCompanyFields.ts)。

## 文件头注释

本目录的 Vue 文件在 `<script setup>` 开头写注释，TypeScript 文件在导入语句前写注释。每项一行。

```ts
/**
 * 【页面名称】模型管理
 * 【页面路径】模型开发->模型管理
 * 【页面业务场景描述】新建数仓模型时，登记所属项目、库表名称和分层信息。
 */
```

- 页面名称与菜单显示名称一致。页面路径按 `一级菜单->二级菜单->三级菜单` 的顺序填写，只写实际存在的层级。当前菜单最多两级。
- 页面业务场景描述用一句话说明用户在什么情况下使用该页面、要完成什么任务。
- 未接入路由的页面在路径栏注明“暂未接入路由和菜单”。
- 页面内的组件和辅助脚本填写所属页面。多个页面共用时，名称和完整路径按相同顺序用顿号分隔。
- 新增页面或调整菜单时，同步更新文件头和本页索引。
