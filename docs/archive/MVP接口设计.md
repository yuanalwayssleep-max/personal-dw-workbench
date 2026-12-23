# API 接口设计

> 本文保留 MVP 设计。联调时请查看[分模块接口文档](../README.md#接口与联调)及本机 [Swagger UI](http://127.0.0.1:8000/docs)。

## 接口范围

本文介绍最小可行产品（MVP）中两项核心工作流程的接口设计。

- 使用 SQL 工作台
- 管理问题卡片和追溯问题

接口基础路径

- `/api/v1`

## 响应格式

标准响应

```json
{
  "code": 0,
  "message": "ok",
  "data": {}
}
```

分页响应

```json
{
  "code": 0,
  "message": "ok",
  "data": {
    "items": [],
    "page": 1,
    "page_size": 20,
    "total": 100
  }
}
```

## 环境接口

### `GET /api/v1/environments`

用途

- 列出可供选择的公司环境

### `GET /api/v1/environments/{id}`

用途

- 获取指定环境的详情
- 返回基本信息、平台入口和可用能力概览

### `GET /api/v1/environments/{id}/entrypoints`

用途

- 提供查询、任务、元数据和日志门户的快捷链接

### `GET /api/v1/environments/{id}/capabilities`

用途

- 返回能力矩阵，供前端确定可用操作、路由层选择访问方式

## SQL 工作台接口

### `GET /api/v1/sql-assets`

用途

- 获取 SQL 资产列表，供工作台左侧面板展示

建议筛选与分页参数

- `environment_id` 环境 ID
- `sql_type` SQL 类型
- `keyword` 关键词
- `is_favorite` 是否已收藏
- `page` 页码
- `page_size` 每页记录数

### `GET /api/v1/sql-assets/{id}`

用途

- 获取 SQL 详情，供工作台编辑器和右侧上下文面板展示

应返回的内容

- SQL 基本信息
- 最新快照
- 最近的查询运行记录
- 关联的问题卡片

### `POST /api/v1/sql-assets`

用途

- 新建 SQL 资产

### `PUT /api/v1/sql-assets/{id}`

用途

- 更新 SQL 资产

### `POST /api/v1/sql-assets/{id}/favorite`

用途

- 收藏 SQL 资产或取消收藏

### `POST /api/v1/sql-assets/{id}/snapshots`

用途

- 保存 SQL 快照

### `GET /api/v1/sql-assets/{id}/snapshots`

用途

- 列出 SQL 的历史快照

### `GET /api/v1/sql-assets/{id}/snapshots/{snapshot_id}`

用途

- 获取指定快照的详情

### `POST /api/v1/query-runs`

用途

- 记录一次查询运行、门户操作、结果导入或手动录入的结果摘要

### `GET /api/v1/sql-assets/{id}/query-runs`

用途

- 列出指定 SQL 资产的查询运行记录

### `POST /api/v1/sql-assets/{id}/create-incident`

用途

- 使用 SQL 工作台的当前上下文直接创建问题卡片

## 问题卡片接口

### `GET /api/v1/incidents`

用途

- 列出问题卡片

建议筛选与分页参数

- `environment_id` 环境 ID
- `incident_type` 问题类型
- `status` 状态
- `severity` 严重程度
- `keyword` 关键词
- `page` 页码
- `page_size` 每页记录数

### `GET /api/v1/incidents/{id}`

用途

- 获取问题详情

应返回的内容

- 基本信息
- 排查步骤
- 关联的 SQL
- 关联的文件
- 关联的外部资产
- 关联的笔记

### `POST /api/v1/incidents`

用途

- 手动创建问题卡片

### `PUT /api/v1/incidents/{id}`

用途

- 更新问题卡片的核心字段

### `POST /api/v1/incidents/{id}/status`

用途

- 仅更新问题状态

### `POST /api/v1/incidents/{id}/trace-steps`

用途

- 追加排查步骤

### `GET /api/v1/incidents/{id}/trace-steps`

用途

- 按时间线列出排查步骤

### `PUT /api/v1/incidents/{id}/trace-steps/{step_id}`

用途

- 更新指定的排查步骤

### `DELETE /api/v1/incidents/{id}/trace-steps/{step_id}`

用途

- 按需删除指定的排查步骤

### `POST /api/v1/incidents/{id}/links`

用途

- 将 SQL、文件、外部资产或笔记关联到问题卡片

### `GET /api/v1/incidents/{id}/links`

用途

- 按类型分组返回关联对象，供证据面板展示

### `DELETE /api/v1/incidents/{id}/links/{link_id}`

用途

- 解除问题卡片与指定对象的关联

## 文件与外部资产接口

### `POST /api/v1/files`

用途

- 上传 CSV 文件、Excel 文件、截图、日志或文本文件

### `GET /api/v1/files/{id}`

用途

- 获取文件详情，供问题详情页和资产视图展示

### `POST /api/v1/external-assets`

用途

- 创建对外部数据表、任务、日志、看板或文档的引用

### `GET /api/v1/external-assets/{id}`

用途

- 获取外部资产引用的详情

## 知识库接口

### `GET /api/v1/knowledge-notes`

用途

- 列出知识笔记

### `POST /api/v1/knowledge-notes`

用途

- 新建知识笔记

### `PUT /api/v1/knowledge-notes/{id}`

用途

- 更新知识笔记

### `POST /api/v1/incidents/{id}/generate-knowledge-note`

用途

- 根据问题处理结果生成知识笔记草稿

## 首页与搜索接口

### `GET /api/v1/dashboard/home`

用途

- 返回首页所需的汇总数据

建议返回的内容

- 当前环境概览
- 最近使用的 SQL 资产
- 待处理问题
- 最近编辑的笔记
- 快捷入口

### `GET /api/v1/search`

用途

- 在各类资产中执行全局搜索

建议按对象类型分组展示搜索结果。

- SQL 资产
- 问题卡片
- 知识笔记
- 外部资产
- 文件

## 实现优先级

### P0

- 查询环境列表和详情
- SQL 资产的增删改查
- 创建 SQL 快照
- 创建查询运行记录
- 问题卡片的增删改查
- 添加排查步骤
- 为问题卡片添加关联对象
- 上传文件
- 创建外部资产引用
- 汇总首页数据

### P1

- 查询历史快照
- 查询运行记录列表
- 从 SQL 工作台快速创建问题卡片
- 更新问题状态
- 查询问题卡片的关联对象
- 知识笔记的增删改查
- 根据问题卡片生成知识笔记
- 全局搜索

## 登录、注册与管理员用户管理（REQ-000007）

详细请求、响应、错误码、前端跳转和部署约定见 [表结构与接口契约](../requirements/REQ-000007/表结构与接口.md)。现有业务接口统一要求 Bearer 登录令牌；注册、登录与健康检查公开。
