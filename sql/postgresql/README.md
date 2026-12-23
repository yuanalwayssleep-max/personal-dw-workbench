# PostgreSQL 脚本与升级顺序

[数据模型](../../docs/database/数据模型.md) · [业务表名迁移对照](../../docs/database/业务表名迁移对照表.md) · [配置与备份](../../docs/operations/配置与备份.md)

## 选择入口

| 场景 | 操作 |
| --- | --- |
| 首次建库 | 在仓库根目录按[建库说明](../../README.md#数据库初始化说明)执行 [init/init.sql](init/init.sql)。脚本用 `\ir` 从自身目录加载[基础结构](init/schema.sql)、[元数据](maintenance/business_metadata.sql)和[审计规则](maintenance/table_standards.sql)。同名角色或库已存在时停止。随后仍需运行下方升级命令，登记主库版本。 |
| 正常部署或升级 | 停写并备份，执行下方升级和校验命令。检查全部通过后启动新后端。不要按文件名批量运行 SQL。 |
| 早期 24 表库 | 先按[历史升级说明](../../docs/database/数据模型.md#从-24-张表升级)核对数据，由表所有者运行 [24 表升级脚本](migrations/migrate_24_to_20.sql)。该脚本包含删表操作。 |

## 主业务库升级

在 `backend` 目录核对 `APP_ENV` 和对应环境的 `DEV_DATABASE_URL` 或 `PROD_DATABASE_URL`，使用有建表及修改结构权限的账号执行。已有空库也可以直接运行这两条命令。

```bash
.venv/bin/python -m app.core.deployment
.venv/bin/python -m app.core.deployment --check
```

默认按主业务库、工作台、LangGraph 检查点、独立 Agent 任务库的顺序处理。可在任一命令后追加 `--scope business`、`--scope workbench`、`--scope checkpoints` 或 `--scope agent-tasks`。部署与服务须使用同一环境和工作目录。

各存储独立提交。工作台迁移与运行实例互斥。检查点使用非阻塞会话锁及框架自带升级，建索引等步骤可能已经提交。代码任务只在部署时创建 PostgreSQL 表，升级限制见[代码任务迁移](#代码任务迁移)。失败后保持停写，核对已完成项和失败项实际结构，排除问题后重试，再运行完整的 `--check`。若需整体回退，使用同一停写点的备份和兼容的应用版本。

主业务库升级按当前 schema 获取事务锁，仅执行未登记的版本。在 `t_sys_schema_migration` 中每个版本对应一行。已有库首次升级按未登记的基线处理。主业务库校验与应用启动共用只读检查逻辑，检查版本连续性、所有 ORM 表和必要列。缺少版本先升级，版本超前、记录断档或字段缺失则停止，核对应用版本、备份和实际表结构。不要手工补写版本号。日常启动不执行存储升级。后台任务恢复仍会按业务规则更新过期记录。

### 执行顺序

1. [主库基线 20261211_01](../../backend/app/core/schema.py)在同一事务中执行[主业务表改名](migrations/rename_business_tables.sql)、旧版本检查及[提示词改名](migrations/rename_prompt.sql)，再由 ORM 补建缺失表。
2. 按顺序升级[服务器](schema/create_server.sql)、[仓库凭据](migrations/add_code_repo_credentials.sql)、[环境凭据列](migrations/20261211_01_environment_credentials.sql)、[需求自动执行](migrations/migrate_requirement_automatic_execution.sql)、[需求提出](migrations/add_requirement_proposal.sql)、[列表管理](migrations/add_requirement_list_management.sql)和[归档](migrations/migrate_requirement_archive_completion.sql)，最后补齐元数据与审计规则。
3. `20261211_02` 为运行中的需求事件补建部分索引 `idx_req_requirement_event_running`。
4. `20261222_01` 保留历史版本位置，空库跳过已下线的模版结构。
5. [下线迁移 20261222_02](migrations/20261222_02_retire_container_sandbox.sql) 删除 10 张旧容器和沙箱管理表及项目绑定字段。备份后再升级。遇到其他依赖时整个事务回滚。
6. [Compose 沙箱 20261222_03](migrations/20261222_03_compose_sandbox.sql) 新增沙箱和服务配置两张表，升级程序安装审计触发器。沿用服务器和镜像清单，不操作远端 Docker。
7. [AI 用量采集 20261223_01](migrations/20261223_01_agent_usage.sql) 新增智能体执行与模型请求两张表及审计规则。以本次升级登记时间为采集起点，历史会话和轮次仍从问答表统计，不回填历史模型用量。
8. [单会话 20261223_02](migrations/20261223_02_single_qa.sql) 将问答约束为每位用户一个会话。
9. [问答附件 20261223_03](migrations/20261223_03_qa_attachment.sql) 新增附件表、索引和消息外键，升级程序安装审计触发器。升级时保留原有消息。备份和恢复时同步处理私有附件目录。
10. [角色权限 20261223_04](migrations/20261223_04_rbac.sql) 由 ORM 创建授权表，再初始化角色与权限。
11. [模型配置 20261223_05](migrations/20261223_05_llm_model.sql) 由 ORM 建立 `t_llm_model_config` 并安装审计触发器，再授予系统管理员读取及管理权限。不会导入环境变量中的凭据。
12. [合并工作台 20261224_02](migrations/20261224_02_merge_workbench.sql) 在主库升级事务内将 12 张工作台表、归属序列、索引和约束原地移入 public，触发器改用 public.stamp_row_audit()。先停写并备份，旧表必须已升级到 t_dev_*。同名冲突、审计函数不一致、任务运行中或旧模式仍有其他对象时回滚。外部 SQL 中的 workbench.t_dev_* 需要切换至 public.t_dev_*。
13. [项目代码仓库 20261224_03](migrations/20261224_03_project_repo.sql) 为项目增加可空 repo_id 外键和索引，已有项目默认未绑定。删除仓库只清空引用。回退前备份项目与仓库映射，按同一停写点恢复版本和数据库。
14. [工作台升级](../../backend/app/core/deployment.py)沿用原会话锁，在 public 执行[工作台结构](schema/create_development_workbench.sql)，安装审计规则，拆分 PostgreSQL 存量任务并回读，再执行[任务约束与版本登记](migrations/20261224_04_finalize_workbench_records.sql)。该步骤由工作台事务调度，可重复执行，失败时本事务回滚。版本 `20261224_01` 移除旧 dw 分析视图，工作台初始化不再创建这些视图。

主业务库在提交前校验结构，执行失败时该库本次变更和版本记录一起回滚。排除错误后重新执行。已提交版本需要回退时，先停写并核对新增数据，再从兼容备份恢复。

### 环境凭据增量升级

适用于已完成业务表改名的旧库。基线升级时在两张环境表上幂等增加可空的 `TEXT` 密文列，保留原列供过渡读取。原有主外键、索引及关联关系不变。旧版密码迁移入口已下线，启动不转换历史数据。执行顺序、校验及回退见[环境凭据迁移](../../docs/operations/配置与备份.md#环境凭据迁移)。

## 脚本分类与版本管理

- [init](init/) 保存新库入口和基础结构。[schema](schema/) 按业务模块保存建表及兼容脚本。修改共用结构时同步核对新库基线、ORM 与升级测试。
- [migrations](migrations/) 保存版本差异。新增文件使用 `YYYYMMDD_NN_变更说明.sql`，说明用小写英文下划线，已有脚本保留原名。登记适用版本、执行入口、前置条件、重复执行结果和回退方式。新增文件需显式接入调用方或标明手动执行。
- [maintenance](maintenance/) 包含审计、元数据和人工维护脚本。[旧版注释补丁](maintenance/update_table_comments.sql)只覆盖早期部分表，当前升级流程使用 `business_metadata.sql`。
- 旧版 [init_schema.sql](../archive/init_schema.sql) 只供查阅。

工作台通过 `public.t_dev_migration_history` 记录数据升级版本。主业务库在 `MIGRATIONS` 末尾按版本递增登记新步骤，已发布的升级步骤保留原有语义。LangGraph 检查点、工作台数据、Agent 任务表由同一部署命令分别升级。升级失败先核对事务回滚和版本记录，避免直接手改迁移状态。

## 代码任务迁移

新部署和已完成 PostgreSQL 迁移的环境使用上方统一部署命令。单独升级代码任务可追加 --scope agent-tasks，执行[任务表结构](schema/create_agent_tasks.sql)、审计规则和完整性检查。服务与升级互斥，维护前先停写备份。

本版本不再读取 SQLite，也不提供旧快照导入参数。仍有未迁移工作台任务或独立任务时，先用具有导入能力的旧版本在隔离环境迁移并核对任务、轮次、日志和补丁，再切换。回退时使用同一个停写点的 PostgreSQL 备份及匹配的应用版本，保留原始历史文件。
