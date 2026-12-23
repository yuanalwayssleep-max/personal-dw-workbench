# personal-dw-workbench

个人数仓工作台，集中管理公司、项目和开发环境，支持需求分析、代码开发、测试验证与数仓管理。

[快速启动](#快速启动) · [数据库初始化](#数据库初始化说明) · [代码开发入口](#代码开发入口) · [Agent SDK 接入](backend/README.md#agent-sdk-接入) · [文档索引](docs/README.md)

| 功能 | 可执行的操作 |
| --- | --- |
| 智能问答与需求分析 | 提问、生成产品设计与技术方案、整理验收标准，通过 `/code_agent` 发起代码任务 |
| 代码开发 | 管理代码仓库和开发任务，查看执行进度与代码差异 |
| 数仓开发 | 管理模型、SQL、规范标准、业务口径和指标体系 |
| 基础管理 | 管理公司、项目、服务器、镜像、[Compose 沙箱](docs/operations/环境管理.md#沙箱管理)和用户 |

## 开发环境要求

- **后端**使用 Python 3.12 及以上版本和 uv。主要依赖为 FastAPI、SQLAlchemy、Pydantic Settings、LangChain 和 LangGraph。
- **前端**使用 Node.js 18+ 和 npm 9+。主要依赖为 Vue 3、TypeScript、Vite、Pinia、Vue Router 和 Element Plus。
- **数据库**使用 PostgreSQL 15 及以上版本，保存业务数据和 LangGraph 检查点。
- **项目代码执行**通过 [CODE_AGENT_PROJECTS](docs/operations/开发工作台.md#环境配置) 绑定云服务器上的 Compose 开发服务，需配置 SSH、Git 和项目测试命令。

## 快速启动

以下命令均从仓库根目录执行。首次部署先完成[数据库初始化](#数据库初始化说明)，已有数据库首次切换到此版本也要执行下方升级命令。

### 1. 配置后端

按照[环境配置模板](backend/README.md#环境配置模板)创建 `backend/.env`，设置 `APP_ENV`、对应环境的两个数据库连接和 `DEEPSEEK_API_KEY`。开发使用 `dev` 和 `DEV_*`，生产使用 `prod` 和 `PROD_*`。执行数据库升级前核对目标环境。

`DEEPSEEK_MODEL` 默认为 `deepseek-flash`，`DEEPSEEK_THINKING` 默认为 `disabled`。需要时可设置为 `enabled` 开启[思考模式](https://api-docs.deepseek.com/zh-cn/guides/thinking_mode/)。

替换两个数据库连接串中的密码占位符，密码中的 URL 保留字符需做百分号编码。进程环境变量优先于 `backend/.env`。修改配置后重启后端，密钥只保存在本地或部署环境中。

### 2. 启动后端

在第一个终端运行以下命令。首次安装或依赖变化时创建虚拟环境、安装依赖。首次部署或升级前，暂停旧服务写入并[备份数据库](docs/operations/配置与备份.md)，再按下方命令统一升级主业务库、工作台、检查点和独立 Agent 任务库。日常重启可直接启动 Uvicorn。

```bash
cd backend
uv sync --locked --no-install-project --python 3.12
source .venv/bin/activate
python -m app.core.deployment
python -m app.core.deployment --check
python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

打开[健康检查](http://127.0.0.1:8000/health)，预期返回 `{"status":"ok"}`。接口参数和响应可在 [Swagger UI](http://127.0.0.1:8000/docs) 查看。

### 3. 初始化管理员并启动前端

首次完成数据库升级后，在第二个终端执行一次管理员初始化。按提示设置 8 至 20 位、同时包含字母和数字的密码。已有 `admin` 账号时可跳过。

```bash
(cd backend && .venv/bin/python -m app.core.deployment --bootstrap-admin)
```

在同一终端启动前端。

```bash
cd frontend
npm install
npm run dev
```

访问[工作台](http://127.0.0.1:5173/)并登录。Vite 将 `/api` 代理到 `http://127.0.0.1:8000`。新注册的账号需要管理员审核后才能登录。

## 代码开发入口

| 入口 | 执行方式 | 任务数据 |
| --- | --- | --- |
| [开发工作台](docs/operations/开发工作台.md) | 需求分析、云端沙箱编码、单测、回归与确认发布 | PostgreSQL 的 `public.t_dev_*` 表 |
| [智能问答](#在智能问答中使用-code_agent) | 复用项目绑定的 Compose 开发服务 | PostgreSQL `t_agent_task*` |

## 在智能问答中使用 code_agent


### 准备项目沙箱

在[开发工作台环境配置](docs/operations/开发工作台.md#环境配置)中按项目 ID 设置 `CODE_AGENT_PROJECTS`，指定已启动的沙箱、开发服务和登记仓库。问答与工作台共用项目沙箱，每个任务创建独立目录。项目未绑定时不会创建本机容器。

提交者须具有代码执行权限、是项目创建人且能访问该沙箱。仓库 HTTPS 地址必须与登记信息一致，分支省略时使用登记分支。仓库只匹配本人一个项目时可以省略 `project_id`，匹配多个时必须指定。沙箱镜像由服务端管理，指令不接受 `sandbox.image`。

### 配置模型

在 `backend/.env` 中统一配置模型并重启后端。代码任务使用同一配置，提交和续跑时均不接受 `llm` 参数。

```dotenv
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_API_KEY=<你的模型服务密钥>
DEEPSEEK_MODEL=deepseek-flash
DEEPSEEK_THINKING=disabled
```

模型 ID 与[环境变量示例](backend/README.md#环境配置模板)一致，请以服务商实际支持的模型为准。

### 从智能问答提交、查询和取消

登录后打开[智能问答](http://127.0.0.1:5173/#/data-qa)，将示例项目 ID 和地址替换为实际绑定的项目 ID 和仓库地址后发送第一条指令。用返回的 `task_id` 替换后两条指令中的 `<task_id>`，按需查询或取消。

```text
/code_agent {"project_id":"p1","requirement":"为解析器补齐空输入测试并运行相关测试","repo_url":"https://github.com/example/demo.git"}
/code_agent get <task_id>
/code_agent cancel <task_id>
```

- 聊天指令使用后端的模型配置。不要把密钥写进聊天消息或仓库 URL。访问 GitHub 私有仓库可在后端配置 `GITHUB_ACCESS_TOKEN`。
- 如需续跑，首次提交时增加 `"sandbox":{"keep_alive":true}`。再次提交时带上原 `task_id`、仓库、分支和新需求。最后一次续跑省略 `keep_alive` 即可释放任务目录。项目、仓库、分支、沙箱绑定和容器身份均须保持一致。旧本机任务可查询，不能续跑。
- 问答代码任务默认超时 1800 秒。任务保存在 PostgreSQL 的 `public.t_agent_task*`，每个库仅运行一个后端进程。升级前请阅读[迁移说明](sql/postgresql/README.md#代码任务迁移)。

## 数据库初始化说明

仅在首次建库时，以有建库和创建角色权限的 PostgreSQL 用户执行以下命令。示例使用本机 `/tmp` 套接字和 5432 端口，按实际安装位置调整。

```bash
psql -X -h /tmp -p 5432 -d postgres -f sql/postgresql/init/init.sql
```

[初始化脚本](sql/postgresql/init/init.sql)会提示设置 `personal_dw_app` 的密码，创建 `personal_dw_workbench` 数据库，再加载 [schema.sql](sql/postgresql/init/schema.sql)。已有同名数据库或角色时脚本会停止。接着按[后端启动步骤](#2-启动后端)执行 `app/core/deployment.py` 登记版本。日常启动无需重新建库或导入演示数据。

完整流程见 [SQL 脚本与升级顺序](sql/postgresql/README.md)和[配置与备份](docs/operations/配置与备份.md)。使用旧版 24 表结构时，请先备份并暂停服务，由表所有者执行一次[升级脚本](sql/postgresql/migrations/migrate_24_to_20.sql)。已升级的数据库无需重复执行。

## 常用命令

| 操作 | 在仓库根目录执行 |
| --- | --- |
| 日常启动后端 | `cd backend && .venv/bin/python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000` |
| 日常启动前端 | `npm run dev --prefix frontend` |
| 前端类型检查和构建 | `npm run build --prefix frontend` |
| 查看代码任务容器 | `docker ps -a --filter label=workbench.code_agent` |

## 文档入口

[完整文档索引](docs/README.md) · [项目工程结构](docs/architecture/项目工程结构.md) · [后端说明](backend/README.md) · [前端说明](frontend/README.md) · [业务表名迁移对照](docs/database/业务表名迁移对照表.md)
