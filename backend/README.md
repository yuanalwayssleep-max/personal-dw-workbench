# 个人数仓工作台后端

业务接口统一使用 `/api/v1`，健康检查保留 `/health`。详见[路由清理记录](../docs/architecture/双前缀接口下线评估.md)。

后端使用 FastAPI 和 SQLAlchemy 提供业务接口。需求分析与智能问数使用 LangGraph，自研代码 Agent 直接调用模型 API，项目开发、测试和发布使用绑定的远程 Compose 开发服务。

- **开发与评审** · [后端代码开发规范](../docs/standards/后端代码开发规范.md) · [项目后端架构优化报告](../docs/architecture/项目后端架构优化报告.md) · [业务数据库设计与开发规范](../docs/standards/业务数据库设计与开发规范.md)
- **首次运行** · [安装依赖](#安装依赖) · [配置数据库和模型](#postgresql-配置) · [启动服务](#启动服务) · [初始化管理员](../README.md#3-初始化管理员并启动前端)
- **排查问题** · [自检命令](#自检命令) · [数据库部署命令](#数据库部署命令) · [后端架构与目录迁移](../docs/architecture/后端架构与目录对照.md)
- **模型与执行** · [智能问数](../docs/architecture/Agent与会话.md#智能问数) · [开发工作台](#开发工作台) · [代码任务的执行方式](../README.md#代码开发入口) · [文档索引](../docs/README.md)
- **运维** · [配置与备份](../docs/operations/配置与备份.md) · [服务器、镜像与数据库连接](../docs/operations/环境管理.md) · [SQL 目录与升级顺序](../sql/postgresql/README.md)

## 目录说明

```text
backend/
├── app/
│   ├── modules/         # 按业务组织路由、请求模型、服务和数据访问
│   ├── agent_engine/    # 模型工厂、对话协议、Agent 构建和调用
│   ├── agents/          # 需求分析、开发执行器和智能问数
│   ├── workflow/        # 工作台节点定义、前置校验和状态流转
│   ├── infrastructure/  # Git、Docker、SSH、数据库探活
│   ├── workers/         # 生成任务恢复、镜像拉取
│   ├── core/            # 配置、数据库、应用生命周期、凭据处理
│   ├── shared/          # 跨模块共用的数据结构
│   └── models/          # SQLAlchemy 映射集中注册
├── tests/
├── .env                # 本机私有配置，不提交 Git
├── pyproject.toml      # SDK 依赖、工作台依赖组和构建配置
├── uv.lock             # uv 生成的版本锁
└── README.md
```

详见[后端架构与目录迁移对照表](../docs/architecture/后端架构与目录对照.md)。

## 安装依赖

使用 Python 3.12 和 uv，从仓库根目录进入后端目录。

```bash
cd backend
uv sync --locked --no-install-project --python 3.12
source .venv/bin/activate
```

[pyproject.toml](pyproject.toml) 的 project.dependencies 定义 SDK 运行依赖，backend 组补齐工作台专用依赖，uv 默认安装该组。工作台从 app 导入源码，使用 --no-install-project 避免在环境里再安装一份 SDK。uv sync 会移除环境中未声明的包，请使用项目专属虚拟环境。变更依赖后执行 uv lock 并提交 [uv.lock](uv.lock)，部署时使用 --locked 检查版本一致性。

## PostgreSQL 配置

已有数据库切换到此版本时也需要先升级主业务库。首次建库请参阅[数据库初始化说明](../README.md#数据库初始化说明)，初始化脚本会创建用户、数据库和业务表。

### 环境配置模板

在 backend 目录创建权限为 600 的 `.env`，复制下方模板并替换密码和模型密钥。数据库密码中的 URL 保留字符需做百分号编码。不要直接在 Shell 中 source 此文件。进程环境变量优先，修改后重启后端。

`APP_ENV` 必须明确设置为 `dev` 或 `prod`。只要求当前环境的两条连接，分别供 SQLAlchemy 和 Psycopg 使用。目标主机、端口、库名和账号必须一致。工作区和附件目录无需配置，服务按 APP_ENV 在当前服务账号的 ~/personal-dw-workbench-data/ 下分环境按需创建。不要把生产凭据复制到只需开发权限的环境。

```dotenv
# 只填写当前部署需要的环境。生产节点设置 APP_ENV=prod，并删除 DEV_ 行。
APP_ENV=dev
DEV_DATABASE_URL=postgresql+psycopg2://personal_dw_dev:your_password@127.0.0.1:5432/personal_dw_workbench_dev
DEV_PSYCOPG_DATABASE_URL=postgresql://personal_dw_dev:your_password@127.0.0.1:5432/personal_dw_workbench_dev

# 仅在需要连接生产库时启用下列两行。
# PROD_DATABASE_URL=postgresql+psycopg2://personal_dw_app:your_password@127.0.0.1:5432/personal_dw_workbench
# PROD_PSYCOPG_DATABASE_URL=postgresql://personal_dw_app:your_password@127.0.0.1:5432/personal_dw_workbench

DEEPSEEK_API_KEY=

# 可选配置。下方为本地开发默认值，部署生产环境时关闭 DEBUG。
APP_NAME=Personal DW Workbench API
DEBUG=true

# 所有 Agent 统一使用 DEEPSEEK_MODEL。思考模式可选 disabled 或 enabled。
DEEPSEEK_MODEL=deepseek-flash
DEEPSEEK_THINKING=disabled
DEEPSEEK_BASE_URL=https://api.deepseek.com

# 智能问答附件。网关不接收图片时改用 disabled。
QA_IMAGE_INPUT=inline

# 可选，服务器密码测试使用的已核验 SSH 主机公钥文件。默认使用 ~/.ssh/known_hosts。
# SSH_KNOWN_HOSTS=/etc/ssh/ssh_known_hosts
# GitHub 只读令牌可选。保存仓库令牌、服务器凭据时需要 Fernet 密钥。
GITHUB_ACCESS_TOKEN=
CODE_DEV_ENCRYPTION_KEY=

# 代码开发每轮最大执行步数。
CODE_AGENT_MAX_STEPS=40

# 问答和工作台按项目 ID 绑定已启动的 Compose 沙箱，container 填开发服务名。示例部署与健康检查工具需预装。
# 项目可设置 "python_venv":true 和 "prepare":["python3","-m","pip","install","-r","requirements.txt"]。
# 需镜像支持 venv。Node 项目使用 "prepare":["npm","ci"]，避免全局安装。
CODE_AGENT_PROJECTS={}
# CODE_AGENT_PROJECTS='{"p1":{"sandbox_id":12,"container":"api","repo_id":7,"unit":["python3","-m","pytest","tests/unit"],"regression":["python3","-m","pytest","tests/regression"],"target":"staging","deploy":["/opt/release/deploy","staging"],"health":["/opt/release/check","staging"]}}'

DEVELOPMENT_TIMEOUT_SECONDS=1800

# 可选。仅用于对历史密钥做模型日志脱敏，不参与模型调用。
# CUSTOM_API_KEY=

# 模型调用正文。关闭采集仍保留统计和过期清理。
MODEL_LOG_ENABLED=true
MODEL_LOG_RETENTION_DAYS=30
MODEL_LOG_COMPRESSION_LEVEL=3
MODEL_LOG_MAX_BYTES=5242880
MODEL_LOG_QUEUE_MAX_ITEMS=128
MODEL_LOG_QUEUE_MAX_BYTES=33554432
MODEL_LOG_CLEANUP_BATCH_SIZE=500
```

旧部署升级时把原业务库和工作区配置按真实用途加上 DEV_ 或 PROD_ 前缀。旧版 APP_ENV 可能与实际数据库不一致，应逐项核对。同步调整挂载位置到 backend/.env。未加前缀的数据库连接和工作区配置不再生效。开发验证按[开发库说明](../docs/operations/配置与备份.md#本机开发库)执行。

## 启动服务

首次部署或升级时，在 `backend` 目录按[升级说明](../sql/postgresql/README.md)依次运行以下命令。已有库须先停写并备份。日常启动只需最后一条，四项存储均通过只读检查后才开始任务恢复。

```bash
.venv/bin/python -m app.core.deployment
.venv/bin/python -m app.core.deployment --check
.venv/bin/python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

启动后确认日志出现 `Application startup complete`，[健康检查](http://127.0.0.1:8000/health) 返回 HTTP 200，再验证受影响的业务接口。重载进程监听端口时，工作进程仍可能因存储检查失败而退出。遇到这种情况，先运行 `.venv/bin/python -m app.core.deployment --check` 核对结构。接口可在 [Swagger UI](http://127.0.0.1:8000/docs) 查看。

### 模型任务超时与重试

需求节点调用模型限时 180 秒，智能问数限时 120 秒，各预留 10 秒回写时间。需求自动设计整条流程最长 600 秒。服务启动时和运行期间每 30 秒检查过期记录，每批最多处理 50 条需求和 50 个问数会话。被锁定的记录留到后续检查。超时后可立即重试，无需等待后台扫描。

服务重启保留未到期的执行记录，避免误伤仍在运行的请求。到期后记录失败，保留已有文档。用户通过重新提交上游内容、重新发起文档修改或重试原回复来启动新尝试。后台不会自动重放模型调用。

## 数据库部署命令

在 `backend/` 下使用 `.venv/bin/python -m app.core.deployment --help` 查看参数。

业务表已统一使用 `t_` 前缀。原生 SQL、备份恢复及外部报表切换前请查阅[业务表名迁移对照表](../docs/database/业务表名迁移对照表.md)。

[数据模型](../docs/database/数据模型.md)说明注释、索引和审计字段。日常启动无需执行部署命令。

- `app.core.deployment` 默认升级全部存储，`--check` 只读核对结构，`--scope` 指定单项。旧版 24 表结构应先执行 [迁移脚本](../sql/postgresql/migrations/migrate_24_to_20.sql)。

## CORS

当前允许的来源包含：
- `localhost`
- `127.0.0.1`
- `10.238.8.51`

如果更换前端访问 IP，请同步更新 [CORS 配置](app/main.py)。

## 自检命令

### Python 语法检查

```bash
source .venv/bin/activate
python -m py_compile $(find app -name '*.py')
```

### 健康检查

```bash
curl http://127.0.0.1:8000/health
```

## REQ-000007 登录与用户管理

联调契约与表结构见 [账号体系文档](../docs/requirements/REQ-000007/表结构与接口.md)。所有业务 API 现在要求 `Authorization: Bearer <token>`，注册和登录公开，用户管理仅管理员可用。未携带有效登录凭证时，受保护接口返回 401。

部署时先执行 `.venv/bin/python -m app.core.deployment` 创建表，再执行 `.venv/bin/python -m app.core.deployment --bootstrap-admin`，安全输入管理员初始密码。也可通过部署环境变量 `BOOTSTRAP_ADMIN_PASSWORD` 注入，不要写入仓库。重复执行不会重置已有管理员；初始化应在对外开放注册之前完成。

专项验证使用 `APP_ENV=dev .venv/bin/python -m unittest tests.test_auth -v`。用例只写独立 PostgreSQL schema，覆盖登录锁定、会话撤销、管理员权限、注册唯一性及并发。

## 开发工作台

工作台使用当前环境的 `DEV_DATABASE_URL` 或 `PROD_DATABASE_URL` 指向的 PostgreSQL 数据库，业务表统一位于 `public`，使用 `t_dev_` 前缀。旧库先停止后端并执行主库迁移 `20261224_02`，再执行工作台升级。部署命令升级工作台时，在同一事务中运行[建表脚本](../sql/postgresql/schema/create_development_workbench.sql)，在 PostgreSQL 中拆分存量任务并回读校验，通过后记录 task-records-v2。旧 SQLite 文件不再自动导入。尚未迁移的环境须先用保留导入能力的旧版完成迁移并核对数据，再部署当前版本。

- `t_dev_task` 保存任务，`t_dev_task_node` 管理阶段和子节点，`t_dev_task_node_run` 按轮次保存设计文档和提示词快照。`t_dev_task_message`、`t_dev_task_file` 保存对话与文件快照。
- `t_dev_task_node_log` 每条节点事件一行，按任务、节点、轮次及递增编号查询。接口仍返回原有 events 数组。
- `t_dev_sub_stage`、`t_dev_sub_stage_version`、`t_dev_sub_stage_generation_log` 仅用于历史五节点记录和旧库导入。新任务不创建这些记录。
- `t_dev_flow_run` 保存子流程与差异，`t_dev_flow_log` 按字节偏移保存脱敏输出，支持断点读取。
- 设计文档随执行轮次保存到 PostgreSQL，既有本地副本保留。工作台仍使用文件锁，需单实例运行。问答代码任务使用 PostgreSQL 的 `t_agent_task*` 表。
- [数据监控与任务调度](../docs/architecture/数据监控与任务调度后端下线评估.md)的管理接口及定时执行器已从代码移除。部署时确认旧实例退出，保留历史表及环境删除保护。全局搜索过渡期返回 `incidents: []`。
- 仓库同步使用 PostgreSQL 会话锁，需直连或使用会话级连接池。每个持锁任务额外占用一个物理连接。按当前并发上限，每个实例需在常规连接池之外为仓库同步预留 2 个连接（含排队）。部署前核对数据库连接余量，详见[后台任务与工作台并发](../docs/architecture/后端架构与目录对照.md#后台任务与工作台并发)。

```sql
SELECT id, node_code, attempt_no, event_time, kind, content
FROM public.t_dev_task_node_log
WHERE task_id = '替换为开发任务ID'
ORDER BY id;
```

### 开发流程与历史接口

- [Compose 沙箱管理](../docs/operations/环境管理.md#沙箱管理)通过 `/api/v1/env/sandboxes` 独立管理服务器上的多服务环境。在 [CODE_AGENT_PROJECTS](../docs/operations/开发工作台.md#环境配置) 配置项目、仓库、沙箱 ID 和服务名。工作台使用任务选定的服务器，核对绑定后在容器内执行开发、测试及确认后的发布命令。
- 旧五节点的独立查询和写入路由已下线。任务详情不再返回旧字段 `sub_stages`，请使用 `dev_flows`。历史数据保留，测试和发布仅接受已完成的新三阶段交付。通过 `/api/v1/dev-flow/task` 执行子流程。

支持在任务内分别定制六个执行节点的提示词并恢复默认。后端按轮次保存业务模板与节点执行计划，变更提示词会失效对应节点及下游状态，执行中禁止修改；详见下方开发工作台文档。

需求分析依次产出 `任务名称_产品文档.md`、`任务名称_技术方案.md`、`任务名称_验收标准.md`，可按轮次下载。旧记录保留生成时的文件名。

需求分析使用应用内需求分析 Agent 和 DEEPSEEK_MODEL。任务配置与执行限制见[开发工作台](../docs/operations/开发工作台.md)。

## REQ-000033 智能问答附件

按 [接口约定](../docs/api/智能问数接口说明.md#附件上传与预览)上传和预览。按[安装依赖](#安装依赖)同步文件解析依赖，部署时执行主库升级到 `20261223_03`。所有 Agent 使用 `DEEPSEEK_MODEL` 指定的网关模型，`QA_IMAGE_INPUT` 单独控制是否发送图片内容，见[问答模型说明](../docs/architecture/Agent与会话.md#附件问答)。

附件默认存放在当前工作区同级的 `qa-attachments` 私有目录。生产环境可用 `QA_ATTACHMENT_ROOT` 覆盖，开发环境用 `DEV_QA_ATTACHMENT_ROOT`。升级前先按[配置与备份](../docs/operations/配置与备份.md#运行数据目录)迁移旧文件。开发和生产分别挂载，使用多进程时需共享持久化目录。禁止通过静态服务器公开该目录。代理需允许单文件 10 MiB 加表单开销，例如请求体上限 11 MiB。上传后未发送的附件本版无定时回收，需要关注磁盘容量。

## REQ-000016 智能问答 code_agent

问答任务与工作台复用项目绑定的 Compose 开发服务。按[环境配置](../docs/operations/开发工作台.md#环境配置)设置 CODE_AGENT_PROJECTS。没有匹配的项目时拒绝执行。升级前按[代码任务迁移](../sql/postgresql/README.md#代码任务迁移)导入旧数据。

智能问答可使用 `/code_agent` 加任务 JSON，见[指令示例](../README.md#在智能问答中使用-code_agent)。

## 旧版代码任务升级说明

独立 Worker 和两组 `code-dev` 路由已移除，所有旧请求返回 404。旧表和工作目录按原环境保留。升级前确认旧队列已排空，详见[旧版执行器下线记录](../docs/operations/旧版代码开发执行器下线评估.md)。仓库、服务器、环境账户与数据库连接共用 `CODE_DEV_ENCRYPTION_KEY`。新密码只写密文，旧数据按[凭据迁移与回退说明](../docs/operations/配置与备份.md#环境凭据迁移)单独处理。

### 模型调用正文排查

使用系统设置的「模型调度日志」按请求编号查询。详情接口为 GET /api/v1/model-logs/{request_id}，需要 model_log.read 权限。

输出含业务文本，仅在受控终端查看。脱敏无法覆盖所有自由文本中的敏感信息。Zstd 压缩不提供加密，需限制数据库与备份访问权限。MODEL_LOG_ENABLED=false 可关闭正文采集，调用统计和过期清理继续执行。默认保留 30 天，其他 MODEL_LOG_* 选项见[环境配置模板](#环境配置模板)。变更配置后重启后端。

## Agent SDK 接入

SDK 要求 Python 3.12 或更高版本。工作台直接使用源码，外部项目安装同一份源码构建的 wheel。构建配置见 [pyproject.toml](pyproject.toml)。在 backend 目录执行以下命令，安装时请使用接入项目的 Python 环境。首次安装需能获取第三方依赖，离线环境应预先准备依赖包。

```bash
uv build --wheel --out-dir /tmp/workbench-sdk
python -m pip install /tmp/workbench-sdk/workbench_agent_sdk-0.1.2-py3-none-any.whl
```

下面的示例使用本地模型替身，无需密钥、数据库、工作台服务或 Docker。

```python
import asyncio
from langchain_core.language_models.fake_chat_models import FakeListChatModel
from agent_sdk.agents.orchestrator_agent import AgentClient

async def authorize(user_id, action, resource_id):
    return (user_id, action, resource_id) == ("demo", "chat", "1")

async def main():
    model = FakeListChatModel(responses=[
        '{"plan":[{"role":"general","task":"问候"}],"deliver":[]}',
        "你好呀",
        '{"plan":[],"deliver":[1]}',
    ])
    client = AgentClient(namespace="analytics", model=model, authorize=authorize)
    print(await client.chat("demo", 1, "你好"))

asyncio.run(main())
```

生产接入时，由服务端从登录态取用户编号，并在 authorize 中核验业务资源归属和动作。只有显式返回 True 才放行。模型注入 LangChain BaseChatModel，需支持 JSON 规划与复核，生成文档还需支持结构化工具调用。不要向前端开放运行参数、凭据、模型或工作区工厂。

| 方法 | 授权动作 | 接入方职责 |
| --- | --- | --- |
| chat(user_id, conversation_id, question, history=...) | chat | 允许只读问答、设计建议和代码咨询。按时间顺序提供本轮之前的 role/content 消息。没有工作台的代码任务指令或数据库连接。 |
| design(user_id, task_id, node, instruction) | design:product、design:technical、design:acceptance | 传入相应节点和授权范围内的需求、上游文档，处理返回的 status、questions 和 document_markdown。 |
| code(user_id, task_id, instruction, save=..., record=...) | coding | 提供独占临时工作区及成果保存回调。返回摘要和是否发生成功编辑，实际变更、测试与交付由接入方核验。 |

可选的 checkpointer 接受 LangGraph 存储实例。线程按系统名称、用户、动作和业务编号隔离。同一资源的并发写入由宿主串行处理。需要独立轮次时使用不同业务编号。检查点可能包含消息和源码，宿主管理访问、留存与清理。recorder 是同步事件接收函数，可通过 run_id 与 parent_run_id 关联主子执行。模型的 HTTP 日志需由接入方另行配置。SDK 不自动连接工作台的日志库。

### 代码任务工作区

向 AgentClient 注入同步工厂 workspace(user_id, task_id)，每次返回一个绑定独占目录的 [SandboxProvider](app/agent_engine/sandbox.py)。create 负责放入已授权代码并保证创建失败可回滚。exec 在仓库根目录执行参数数组，返回 CommandResult，需要支持 python3。interrupt 停止当前命令，destroy 幂等释放本次目录，close 只关闭连接。服务端负责文件系统、进程、网络和资源限制。不要直接在宿主机执行不受信任的仓库代码。

- 调用 code 时传入异步 record(action, path, exit_code, output) 和 save(provider, summary, edited)。save 需在成果持久化完成后返回，失败必须抛出异常。保存失败或取消时中断失败，会留下工作区供恢复，接入方应记录其绑定。准备或模型失败时默认回收临时工作区。
- 可用 WorkspaceSetup(python_venv=True, prepare=("python3", "-m", "pip", "install", "-r", "requirements.txt"))。Provider 需支持仓库同级的 venv 并在后续命令中启用。Node 项目可配置 prepare=("npm", "ci")。所有准备命令来自服务端可信配置。
- 工作台的 [ProjectBox](app/infrastructure/docker/project_workspace.py) 在绑定的 Compose 服务内按任务分配目录。CODE_AGENT_PROJECTS 的 python_venv 默认关闭，启用需镜像支持 venv。HOME、临时文件、pip 和 npm 缓存按目录隔离。共用容器仍会共享内核、网络及部分系统资源。
- 工作台的开发、测试、发布需要复用工作区。保留期间依赖与源码一同保留。独立代码任务沿用 keep_alive 和已有恢复策略。未增加按时间自动删除目录的任务。

### 代码 Agent 沙箱工具

主 Agent 只在派发编码任务时绑定 [SandboxTool](app/agents/code_development_agent/tools.py)。模型使用 list、read、write、replace、delete 操作当前仓库，使用 changes 查看本轮成功编辑的路径和动作。changes 不包含历史轮次、实际差异或未通过工具产生的改动。最终交付请由接入方核对 Git 差异。

接入方按需在服务端设置固定自测命令。以下示例沿用已注入工作区工厂的 client 和接入方的成果保存、步骤记录函数。

```python
from agent_sdk.agents.orchestrator_agent import WorkspaceSetup

summary, edited = await client.code(
    user_id, task_id, instruction,
    setup=WorkspaceSetup(unit=("python3", "-m", "unittest", "discover", "-s", "tests/unit")),
    save=save, record=record,
)
```

- 工作台在检出前执行 `SandboxRuntime.check_workspace()`。SDK 编码 Agent 可按需发送 `{"action":"check_workspace"}`，不接受额外参数，每轮复用首次成功结果。工具在已授权工作区内创建临时目录，检查文件读写、Python 固定样例和 Git 可用性，退出时清理临时文件。检查失败会停止当前执行。该操作不计入代码修改或正式测试。
- SDK 默认不授予自测能力。配置 unit 后，模型可在成功修改后发送 `{"action":"run_tests"}`。每轮最多实际执行两次，两次之间需有新的成功编辑。工具将退出码和经过脱敏、限长的输出返回模型，便于修复。该动作不能传入参数，也不能指定测试路径。
- 工作台与独立任务从已授权项目读取 unit，比较自测前后的 Git 文件树，变化时停止本轮。正式单测、回归及发布仍由原流程执行。外部 SDK 的 save 回调负责核对代码和正式测试结果，edited 仅表示存在成功的编辑操作。
- 测试会运行仓库内的代码。仅对已隔离的工作区启用，禁止挂载宿主凭据、生产数据或 Docker 套接字。接入方限制网络、资源和执行时长。工作台管理脚本不作为模型工具注册。
