# 页面索引

[路由入口](../app/router/index.ts)维护账号守卫和按页面名称索引的懒加载组件。业务页面见[业务路由](../app/router/routes.ts)与[侧边栏](../app/layouts/AppShell.vue)。用户管理仅管理员可见。

首页（`/home`）展示个人 AI 交互指标、每日趋势和 Agent 使用排行，按需加载图表。开发工作台的执行面板和任务弹窗、代码开发的任务详情和新建弹窗均在首次打开时加载。检查方式见[前端构建说明](../../README.md)。

侧栏依次展示首页 → agent管理 → 开发工作台 → 智能问答 → 项目管理 → 环境管理 → 知识库 → 系统设置。模型开发暂时隐藏，保留原有路由。规范标准、业务口径和指标体系归入知识库。

开发流程、智能问答和[镜像拉取](./environment/images/dockerImagePulls.ts)共用 [usePolling](../shared/composables/usePolling.ts)。浏览器标签隐藏时暂停调度，恢复可见时立即同步。镜像拉取由独立的 Pinia Store 跨页面跟踪，有进行中的任务时每 3 秒查询一次。流程和镜像的状态查询遇到网络故障会延长重试间隔，最长 30 秒。智能问答每秒查询待回复消息。

| 页面名称 | 页面路径 | 路由地址 | 源码 |
| --- | --- | --- | --- |
| 登录 | `登录` | `/login` | [LoginPage.vue](./auth/LoginPage.vue) |
| 注册 | `注册` | `/register` | [RegisterPage.vue](./auth/RegisterPage.vue) |
| 忘记密码 | `忘记密码` | `/forgot-password` | [ForgotPasswordPage.vue](./auth/ForgotPasswordPage.vue) |
| 首页 | `首页` | `/home` | [WorkbenchPage.vue](./home/WorkbenchPage.vue) |
| Agent 架构图 | `agent管理->Agent 架构图` | `/agents/architecture` | [AgentArchitecturePage.vue](./agent/AgentArchitecturePage.vue) |
| 模型调度日志 | `agent管理->模型调度日志` | `/settings/model-logs` | [ModelLogPage.vue](./agent/ModelLogPage.vue) |
| 开发任务管理 | `开发工作台->开发任务管理` | `/development` | [DevelopmentWorkbenchPage.vue](./development/pages/DevelopmentWorkbenchPage.vue) |
| 智能问答 | `智能问答` | `/data-qa` | [DataQaPage.vue](./data-qa/DataQaPage.vue) |
| 项目列表 | `项目管理->项目列表` | `/settings/projects` | [ProjectManagementPage.vue](./projects/ProjectManagementPage.vue) |
| 代码仓库 | `项目管理->代码仓库` | `/knowledge/code-repos` | [CodeRepoManagementPage.vue](./projects/CodeRepoManagementPage.vue) |
| 模型管理 | `模型开发->模型管理` | `/modeling/models` | [ModelManagementPage.vue](./modeling/ModelManagementPage.vue) |
| SQL管理 | `模型开发->SQL管理` | `/modeling/sql` | [SqlManagementPage.vue](./modeling/SqlManagementPage.vue) |
| 规范标准 | `知识库->规范标准` | `/knowledge/standards` | [DataStandardPage.vue](./knowledge/DataStandardPage.vue) |
| 业务口径 | `知识库->业务口径` | `/knowledge/glossaries` | [BusinessGlossaryPage.vue](./knowledge/BusinessGlossaryPage.vue) |
| 指标体系 | `知识库->指标体系` | `/knowledge/metrics` | [MetricDefinitionPage.vue](./knowledge/MetricDefinitionPage.vue) |
| 公司管理 | `系统设置->公司管理` | `/settings/companies` | [CompanyManagementPage.vue](./projects/CompanyManagementPage.vue) |
| 提示词管理 | `系统设置->提示词管理` | `/settings/prompts` | [PromptManagementPage.vue](./system/PromptManagementPage.vue) |
| 模型管理 | `系统设置->模型管理` | `/settings/llm-models` | [ModelManagementPage.vue](./system/ModelManagementPage.vue) |
| 服务器管理 | `环境管理->服务器管理` | `/settings/environments` | [EnvironmentManagementPage.vue](./environment/servers/EnvironmentManagementPage.vue) |
| 数据库管理 | `环境管理->数据库管理` | `/settings/environments/databases` | [DatabaseManagementPage.vue](./environment/databases/DatabaseManagementPage.vue) |
| Docker 镜像管理 | `环境管理->Docker 镜像管理` | `/settings/environments/docker-images` | [DockerImageManagementPage.vue](./environment/images/DockerImageManagementPage.vue) |
| 沙箱管理 | `环境管理->沙箱管理` | `/settings/environments/sandboxes` | [SandboxManagementPage.vue](./environment/sandboxes/SandboxManagementPage.vue) |
| 用户管理 | `系统设置->用户管理` | `/admin/users` | [UserManagementPage.vue](./admin/UserManagementPage.vue) |

## Agent 管理

进入 Agent 架构图时通过[架构接口](./agent/api/agentArchitecture.ts)读取本次服务启动时生成的快照，沿用模型调度日志的查看权限。[图表](./agent/components/AgentArchitectureChart.vue)支持缩放、拖动、收起执行能力和重置视图。点击节点可打开[详情](./agent/components/AgentDetailDrawer.vue)。页面不轮询，重新部署后再次进入即可加载新架构。

[模型调度日志](./agent/ModelLogPage.vue)通过[日志接口](./agent/api/modelLog.ts)分页读取调用记录。点击详情后才加载[详情抽屉](./agent/ModelLogDetail.vue)和对应的输入输出正文。原地址 `/settings/model-logs` 和权限 `model_log.read` 保持不变。

## 智能问答

智能问答直接加载当前用户的唯一对话，向上滚动分页读取历史消息。[附件草稿](./data-qa/useQaAttachments.ts)只在当前页面内保存，单轮最多 3 个、每个不超过 10MB。选择文件后立即上传，收到提问成功响应后清空本轮草稿。上传和发送失败均保留草稿。

[问答接口](./data-qa/api/dataQa.ts)沿用统一客户端的 `/api/v1` 前缀。附件联调需后端支持以下约定。

- `POST /qa/attachment/upload` 每次接收一个名为 `file` 的表单文件，标准响应的 `data` 返回 [QaAttachment](./data-qa/types.ts) 中的标识、名称、大小、类型和解析状态。图片按标识通过 `GET /qa/attachment/{id}/preview` 鉴权读取。
- `POST /data-qa/messages` 仅在有附件时增加 `attachmentIds` 字符串数组。仅附件提问使用“请阅读附件内容”。发送和轮询响应可返回 `attachmentTip`，提示内容未识别或图片理解不可用。
- 历史消息和模型回复通过 `attachments` 返回附件元数据，旧消息可省略。只返回标识无法在刷新后还原文件名和缩略图。若模型回复中的文件提供站内路径 `downloadUrl`（`/qa/attachment/{id}/download`），页面提供单文件下载。附件归属和内容提取由服务端校验及处理。

## 开发工作台

[任务选择](./development/pages/useDevelopmentSelection.ts)跟随地址中的 `task` 参数。同一页面打开另一个任务链接时，会话和流程随编号切换。筛选或翻页时保留当前任务。打开[新建任务弹窗](./development/tasks/DevelopmentTaskDialog.vue)时才加载公司、项目、仓库和开发服务器选项。点击列表行右侧的编辑图标会显示任务保存的项目和仓库，可修改开发服务器，当前会话保持不变。

点击任务后列表自动收起，[任务工作区](./development/pages/DevelopmentWorkspacePage.vue) 通过[工作区接口](./development/api/developmentWorkspace.ts) 并行加载[会话](./development/conversation/DevelopmentChatPanel.vue)和[开发流程](./development/execution/DevelopmentFlowTree.vue)。开发流程标题旁可打开执行管理。[流程状态](./development/execution/useDevelopmentFlow.ts) 在有节点执行时每 10 秒刷新，使用[统一状态颜色](./development/execution/developmentDisplay.ts)。会话输入区的[重新执行节点](./development/execution/ReexecuteNodeDialog.vue) 只重跑选中的节点，保留下游状态。

[执行管理](./development/execution/DevelopmentExecutionPanel.vue) 提供首次执行、停止和发布配置。“节点提示词”入口可定制设计、测试和发布节点的业务要求，支持恢复默认。测试验证和上线发布保留执行历史和[提示词快照](./development/execution/DevelopmentPromptSnapshot.vue)。修改提示词会使对应节点及下游节点回到待执行状态。

[节点执行](./development/execution/useTaskExecution.ts) 负责执行条件、重跑和停止。面板按任务 ID 创建独立的监听周期。[执行日志](./development/execution/useExecutionMonitor.ts) 按节点和轮次通过 SSE 接收新增记录，按事件 ID 去重。连接中断时从最后收到的 ID 开始增量轮询，30 秒后重试推送。隐藏页面或关闭抽屉会断开连接。代码开发子流程仍按字节偏移读取日志。

[开发任务管理](./development/pages/DevelopmentWorkbenchPage.vue) 复用双栏和侧栏组件。需求分析分为产品设计、技术方案设计和验收标准设计，逐级使用上一阶段文档。待执行时可填写补充说明并从标题栏开始执行，执行后只读展示本轮说明。执行中在说明下方显示[本轮执行日志](./development/execution/DevelopmentExecutionLog.vue)，文档生成后切换为[本轮输出文档预览](../shared/components/RequirementDocumentPreview.vue)。三个设计完成后进入代码开发。

[代码开发子流程](./development/execution/DevelopmentSubStages.vue) 分为沙箱准备、代码开发和开发联调，前序成功后由用户手动触发下一项。[子流程状态](./development/execution/useDevelopmentSubStages.ts) 通过[执行接口](./development/api/developmentSubStages.ts) 每两秒刷新执行中的任务，按字节偏移追加日志。仅在 hasMore 为真时连续读取下一页，旧服务仍按偏移探测。查看已读完的终态步骤时，自动轮询仅查询状态，手动刷新会重新获取详情。[执行结果](./development/execution/DevelopmentStageResult.vue) 仅展示每个子流程最近一次的步骤、日志以及配置信息、代码改动对比或自测报告。长日志仅显示最近的内容，截断时会显示提示，切换子流程或轮次时重新计数。

## 项目管理

- [项目列表](./projects/ProjectManagementPage.vue) 新建时沿用工作区当前公司，编辑时保留原公司和查询环境。具备 repo.read 权限时可从[仓库选项](./projects/api/codeRepo.ts)单选项目代码仓库。repoId 传 null 表示解绑，省略表示保留。

- [代码仓库](./projects/CodeRepoManagementPage.vue)使用[仓库登记弹窗](./projects/CodeRepoDialog.vue)维护仓库和 GitHub 凭据，由 [useCodeRepos](./projects/useCodeRepos.ts) 处理分页及手动同步后的状态轮询。编辑时凭据留空会保留原值，也可替换或清除。仓库登记全局生效，原地址 `/knowledge/code-repos` 和权限 `repo.read` 保持不变。
- 项目模块内部使用[仓库接口](./projects/api/codeRepo.ts)管理仓库。新建开发任务通过[项目模块公开入口](./projects/index.ts)查询仓库选项，只获取编号、仓库地址和默认分支。


## 新增表单和表格管理页

- 本地分页沿用 [useManagementList](../shared/composables/useManagementList.ts)。服务端分页参考 [usePagedQuery](../shared/composables/usePagedQuery.ts)，在模块内把接口结果映射为 `{ list, total }`。查询和重置回到首页，翻页、重试和后台刷新沿用上次提交的条件。对象筛选条件在 `normalize` 中复制，避免输入修改已提交条件。
- 查询栏复用 [ManagementFilters](../shared/components/entity/ManagementFilters.vue)。[ManagementPagination](../shared/components/entity/ManagementPagination.vue) 统一窄屏前后翻页，使用 `@change` 接收目标页。需要常驻分页的抽屉可设置 `always-show`。
- 编辑弹窗复用 [ManagementDialog](../shared/components/entity/ManagementDialog.vue)，将保存状态传给 `saving`，取消按钮同步禁用。Element Plus 表单可用 [useDialogForm](../shared/composables/useDialogForm.ts) 管理校验与重复提交，字段错误、提交参数和成功后的列表定位由业务模块决定。

模型管理、系统设置和知识库共用 [SchemaManagementPage](../shared/components/entity/SchemaManagementPage.vue)。它将 [EntitySchema](../shared/types/entitySchema.ts) 中的字段转换为 [EntityManagementPage](../shared/components/entity/EntityManagementPage.vue) 所需的配置，后者负责查询、分页、新建、编辑、详情、历史和删除。各页面保留独立路由。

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

- [公司管理](./projects/CompanyManagementPage.vue) 示范网络方式多值筛选、单选回显和更名。
- [提示词管理](./system/PromptManagementPage.vue) 沿用服务器管理的服务端分页和弹窗布局。[提示词弹窗](./system/PromptDialog.vue) 按开发工作台节点联动加载两级分类，使用[提示词接口](./system/api/prompt.ts) 维护系统提示词。
- [模型管理](./system/ModelManagementPage.vue) 通过[模型接口](./system/api/model.ts)和[列表操作](./system/useModelManagement.ts)分页查询大语言模型、删除配置和手动测试连接。[配置弹窗](./system/ModelDialog.vue) 仅提交本次输入的密钥。这里的配置不影响 Agent 当前使用的模型。
- [服务器管理](./environment/servers/EnvironmentManagementPage.vue) 通过[服务器表格](./environment/servers/ServerResourceTable.vue)和[配置弹窗](./environment/servers/ServerResourceDialog.vue)维护服务器，由 [useServerResources](./environment/servers/useServerResources.ts) 管理分页和删除操作。列表与表单共用 [useServerConnectionTest](./environment/servers/useServerConnectionTest.ts) 测试 SSH 密码登录。
- [数据库管理](./environment/databases/DatabaseManagementPage.vue) 默认打开工作台当前环境，可切换同公司的其他环境。[连接列表](./environment/databases/DatabaseConnectionList.vue) 按更新时间倒序显示，[配置表单](./environment/databases/DatabaseConnectionForm.vue) 通过[数据库连接接口](./environment/api/databaseConnections.ts) 测试或保存四种数据库的连接。编辑时密码留空沿用原值。
- [沙箱管理](./environment/sandboxes/SandboxManagementPage.vue)按 Compose 项目分页。[配置弹窗](./environment/sandboxes/SandboxEditorDialog.vue)选择服务器和镜像，预览并保存服务配置。[详情抽屉](./environment/sandboxes/SandboxDetailDrawer.vue)仅在打开服务列表时通过[沙箱接口](./environment/api/sandboxes.ts)读取远端状态。
- [Docker 镜像管理](./environment/images/DockerImageManagementPage.vue) 通过[镜像接口](./environment/api/dockerImages.ts)按服务器、关键字和镜像名称查询，确认后删除指定服务器上的单个镜像标签。镜像名称与[镜像拉取弹窗](./environment/images/DockerImagePullDialog.vue) 共用预设选项。[任务状态](./environment/images/dockerImagePulls.ts) 每 3 秒更新活动批次，[列表](./environment/images/dockerImageDisplay.ts) 按服务器、仓库和标签匹配状态，支持单项重试。[拉取记录](./environment/images/DockerImagePullResult.vue) 和[层明细](./environment/images/DockerImageDetailDrawer.vue) 与主列表[分别维护页码](./environment/images/useDockerImagePage.ts)。
- [业务口径](./knowledge/BusinessGlossaryPage.vue) 等知识库页面通过 [useKnowledgeConfig](./knowledge/useKnowledgeConfig.ts) 复用通用范围和时间戳规则。隐藏字段保留已有值，新建时读取 `initial`。
- [模型管理](./modeling/ModelManagementPage.vue) 通过 `#list-summary` 在查询区上方展示全部模型的概览，筛选只影响列表和导出结果。公司和项目联动共用 [useCompanyFields](../app/composables/useCompanyFields.ts)。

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
