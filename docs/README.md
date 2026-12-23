# 项目文档索引

[快速启动](../README.md#快速启动) · [后端部署](../backend/README.md) · [前端运行](../frontend/README.md) · [页面与路由](../frontend/src/modules/README.md)

## 开发与维护

| 需要做什么 | 从这里开始 |
| --- | --- |
| 查看架构优化成果 | [项目后端架构优化报告](architecture/项目后端架构优化报告.md) · [后端分批改造](architecture/后端架构评估与优化清单.md) · [项目前端架构优化报告](architecture/项目前端架构优化报告.md) · [接口清理记录](architecture/双前缀接口下线评估.md) |
| 定位代码 | [工程结构](architecture/项目工程结构.md) · [后端目录迁移对照](architecture/后端架构与目录对照.md) · [前端架构优化方案](architecture/前端架构优化方案.md) |
| 修改与验证 | [项目规则](../AGENTS.md) · [AI 代码开发与架构治理规范](standards/AI代码开发与架构治理规范.md) · [后端代码开发规范](standards/后端代码开发规范.md) · [前端规范](../frontend/AGENTS.md) · [注释规范](standards/通用代码注释规范.md) · [验证范围](standards/代码开发测试与验证力度平衡规范.md) |
| 初始化或升级数据库 | [首次建库](../README.md#数据库初始化说明) · [数据模型](database/数据模型.md) · [业务数据库设计与开发规范](standards/业务数据库设计与开发规范.md) · [表名迁移对照](database/业务表名迁移对照表.md) |
| 跟踪开发任务 | [开发工作台](operations/开发工作台.md) · [任务管理](requirements/REQ-000016/任务管理接口.md) · [智能问答代码任务](requirements/REQ-000016/接口与联调.md) |
| 功能下线 | [数据监控与任务调度后端下线清单](operations/数据监控与任务调度后端下线清单.md) |
| 部署与恢复 | [配置与备份](operations/配置与备份.md) · [环境管理](operations/环境管理.md) · [SQL 脚本与执行顺序](../sql/postgresql/README.md) |
| 维护 Agent | [Agent 与会话](architecture/Agent与会话.md) · [工作台提示词](operations/开发工作台.md#节点提示词配置) |
| 维护测试样例 | [测试资源目录](../backend/tests/resource/README.md) |

## 接口与联调

后端启动后，可用 [Swagger UI](http://127.0.0.1:8000/docs) 查看当前参数和响应，用 [OpenAPI JSON](http://127.0.0.1:8000/openapi.json) 导入联调工具。

- [智能问数](api/智能问数接口说明.md)和[需求分析](api/需求分析接口说明.md)涵盖会话、执行状态和结果读取。
- [代码仓库知识库](api/代码仓库知识库接口说明.md)介绍仓库同步。[任务配置与定时任务](api/任务配置与定时任务接口说明.md)仅供查阅历史契约。
- [账号与权限](requirements/REQ-000007/表结构与接口.md)、[需求工作区](requirements/REQ-000021/需求工作区后端接口.md)和[提示词管理](requirements/REQ-000022/提示词管理后端接口.md)按需求编号查阅。

## 产品与设计方案

| 主题 | 资料 |
| --- | --- |
| 整体设计 | [系统架构](product/系统架构.md) · [页面信息架构](product/页面信息架构.md) |
| 需求分析 | [页面设计](product/需求分析页面设计.md) · [流程核查](product/需求分析流程现状与冗余核查.md) |
| 开发与排查 | [代码任务管理](product/代码开发任务管理重构需求设计.md) · [流程原型](assets/development-flow.html) · [SQL 管理](product/SQL管理页设计.md) · [开发与问题溯源线框](product/开发与问题溯源页面线框.md) |

## 历史记录

`requirements/REQ-*/` 保存各次交付的接口约定和验收记录。以下资料中的命令、表名和接口对应当时版本，升级前请核对现行数据模型及后端说明。

- **旧版执行流程** · [独立执行器](requirements/REQ-000013/后端接口与部署.md) · [环境管理](requirements/REQ-000014/后端接口与迁移.md) · [沙箱分栏](requirements/REQ-000017/接口约定与验收.md) · [新增沙箱模板](requirements/REQ-000019/接口约定与验收.md)
- **早期设计与快照** · [工程结构建议](archive/早期工程结构建议.md) · [MVP 接口设计](archive/MVP接口设计.md) · [接口快照](archive/接口文档.md) · [表结构快照](archive/表结构设计.md)
- **历史技术方案** · [需求分析 Agent](archive/需求分析Agent技术方案.md) · [多 Agent 协作](archive/多Agent协作架构设计.md) · [早期数据模型](archive/早期数据模型设计.md) · [开发工作台验证](archive/开发工作台验证记录.md)

## 文档归属与命名

- `standards/` 放规范，`architecture/` 放现行工程设计，`database/` 放数据模型与迁移对照，`operations/` 放部署和操作说明。
- `product/` 放产品方案，`assets/` 放图片与原型，`api/` 放接口说明。文件名使用主题名称，避免新加章节序号。
- 每次交付放在 `requirements/REQ-六位编号/`，按实际产物命名，如 `产品设计.md`、`技术方案.md`、`验收标准.md`。跨需求复用的内容链接到对应主题，避免维护多份副本。
- 已失效的提案和历史快照放入 `archive/`，注明替代文档。仓库内引用采用相对路径，移动时同步检查索引、脚本和测试。
