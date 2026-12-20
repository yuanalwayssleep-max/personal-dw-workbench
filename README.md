# personal-dw-workbench

个人数仓工作台，面向个人数仓开发工程师使用，强调跨公司复用、轻量管理和问题闭环。

当前仓库已经落地的能力重点：
- 公司 / 项目 / 环境管理
- 知识库管理：规范标准、业务口径、指标体系
- 模型管理、SQL 管理
- 问题溯源与基础工作台页面
- FastAPI + Vue 3 的前后端开发环境

## 目录结构

```text
personal-dw-workbench/
├── backend/      # FastAPI + SQLAlchemy 后端
├── docs/         # 产品与技术文档
├── frontend/     # Vue 3 + Vite 前端
├── sql/          # PostgreSQL 初始化脚本见 postgresql/
└── README.md
```

## 技术栈

### 前端
- Vue 3
- TypeScript
- Vite
- Pinia
- Vue Router
- Element Plus

### 后端
- FastAPI
- SQLAlchemy
- Pydantic Settings

### 数据库
- PostgreSQL 15 及以上（SQLAlchemy + psycopg2）
- 本机连接配置保存在 `backend/.env`，示例见 [backend/.env.example](backend/.env.example)。

## 开发环境要求

- Node.js 18+
- npm 9+
- Python 3.9+

## 快速启动

### 1. 启动后端

首次安装时先按下方的[数据库初始化说明](#数据库初始化说明)准备 PostgreSQL 和 `backend/.env`。已有数据库和配置时可直接启动。

从仓库根目录执行以下命令，虚拟环境和依赖只需安装一次。

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

后端启动后可访问：
- 健康检查：`http://127.0.0.1:8000/health`
- API 根前缀：`http://127.0.0.1:8000/api/v1`

### 2. 启动前端

```bash
cd /Users/zz/Documents/Codex/2026-04-23-new-chat-2/personal-dw-workbench/frontend
npm install
npm run dev
```

前端默认地址：
- 本机：`http://127.0.0.1:5173`
- 局域网：`http://你的本机IP:5173`

说明：
- Vite 已将 `/api` 代理到 `http://127.0.0.1:8000`
- 所以前后端本地联调时，不需要额外修改前端 API 地址

## 前后端启动顺序建议

1. 先启动后端 `8000`
2. 再启动前端 `5173`
3. 打开前端页面验证公司管理、项目管理、环境管理等页面

## 数据库初始化说明

仅在本机首次创建数据库时，以有建库和创建角色权限的 PostgreSQL 用户在仓库根目录执行下列命令。

```bash
psql -X -h /tmp -p 5432 -d postgres -f sql/postgresql/init.sql
```

[初始化脚本](sql/postgresql/init.sql)会提示设置 `personal_dw_app` 的密码，创建 `personal_dw_workbench` 数据库，并通过 [schema.sql](sql/postgresql/schema.sql) 创建 28 张空表。已有同名数据库或用户时，脚本会停止。

已有旧版 24 张表时，请先备份并暂停服务，使用表所有者执行一次[升级脚本](sql/postgresql/migrate_24_to_20.sql)。已升级的数据库无需重复执行。约束与兼容性见[数据模型说明](docs/tech/01-数据模型.md)。

首次配置时运行 `cp -n backend/.env.example backend/.env`，将 `DATABASE_URL` 中的密码占位符替换为实际密码。密码里的 URL 保留字符需要进行百分号编码。已有配置时仅编辑需要修改的设置。

日常启动无需再次建库或导入演示数据。更多说明见 [后端文档](backend/README.md)。

## 环境变量说明

后端当前主要使用以下环境变量：

| 变量名 | 说明 | 默认值 |
| --- | --- | --- |
| `APP_NAME` | 应用名称 | `Personal DW Workbench API` |
| `APP_ENV` | 运行环境 | `dev` |
| `DEBUG` | 是否开启调试 | `true` |
| `DATABASE_URL` | PostgreSQL 连接串 | 必填，见 [配置示例](backend/.env.example) |

## 常用命令

### 后端

```bash
cd backend
source .venv/bin/activate
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

### 前端

```bash
cd /Users/zz/Documents/Codex/2026-04-23-new-chat-2/personal-dw-workbench/frontend
npm run dev
npm run build
```

## 文档入口

- 多Agent扩展：[多Agent协作架构设计](docs/tech/多Agent协作架构设计.md)

- 需求分析Agent：[LangChain技术方案](docs/tech/需求分析Agent技术方案.md)

- 需求分析流程：[需求分析页面设计](docs/product/需求分析页面设计.md)

- 实际数据库表结构：[表结构设计](doc/表结构设计.md)

- 产品架构：[系统架构](docs/product/02-系统架构.md)
- 页面信息架构：[页面信息架构](docs/product/04-页面信息架构.md)
- 技术数据模型：[数据模型](docs/tech/01-数据模型.md)
- API 设计：[接口设计](docs/tech/02-接口设计.md)

## 当前建议

当前仓库更适合这样使用：
- 本地开发使用 PostgreSQL，连接信息保存在 `backend/.env`。
- 文档设计和产品方案沉淀：直接维护 `docs/`
