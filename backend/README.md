# Backend

后端基于 FastAPI + SQLAlchemy，提供个人数仓工作台的基础 API。

当前已覆盖的核心模块：
- 公司管理
- 项目管理
- 环境管理
- 知识库管理
- 模型管理
- SQL 工作区
- 智能问数
- 问题溯源

## 目录说明

```text
backend/
├── app/
│   ├── agents/
│   │   ├── common/         # 共享模型工厂和节点协议
│   │   ├── data_qa/        # 智能问数主图、路由与注册
│   │   └── require_agent/  # 需求分析及文档结构化输出
│   ├── core/         # 配置、数据库、通用响应
│   ├── models/       # SQLAlchemy 模型
│   ├── repositories/ # 数据访问层
│   ├── routers/      # FastAPI 路由
│   ├── schemas/      # 请求/响应结构
│   └── services/     # 业务逻辑层
├── init_db.py        # 初始化数据库
├── seed_data.py      # 演示数据脚本
├── backfill_history.py
├── requirements.txt
└── .env.example
```

## 安装依赖

从仓库根目录进入后端目录。

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## PostgreSQL 配置

已有数据库和 `.env` 时可直接启动服务。首次建库请参阅[数据库初始化说明](../README.md#数据库初始化说明)，初始化脚本会创建用户、数据库和 28 张空表。

如果尚未配置连接，在 `backend` 目录下执行 `cp -n .env.example .env`，将 `your_password` 替换为初始化时设置的密码。

```env
DATABASE_URL=postgresql+psycopg2://personal_dw_app:your_password@127.0.0.1:5432/personal_dw_workbench
```

应用固定读取 `backend/.env`。进程环境中的 `DATABASE_URL` 优先于文件中的值。请勿提交包含密码的文件。

## 启动服务

在 `backend` 目录下执行以下命令。

```bash
.venv/bin/python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

启动后地址：
- 健康检查：`http://127.0.0.1:8000/health`
- OpenAPI 文档：`http://127.0.0.1:8000/docs`

## 数据库维护脚本

日常启动无需执行以下脚本。

- `init_db.py` 按当前 ORM 模型补建缺失表。旧版 24 表结构应先执行 [迁移脚本](../sql/postgresql/migrate_24_to_20.sql)。
- `backfill_history.py` 为已有业务记录补充初始变更日志。
- `seed_data.py` 会清空多张业务表后写入演示数据。仅在可丢弃的演示库中使用。

## CORS

当前允许的来源包含：
- `localhost`
- `127.0.0.1`
- `10.238.8.51`

如果你更换了前端访问 IP，需要同步修改：
- `/Users/zz/Documents/Codex/2026-04-23-new-chat-2/personal-dw-workbench/backend/app/main.py`

## 自检命令

### Python 语法检查

```bash
source .venv/bin/activate
python -m py_compile $(find app -name '*.py') init_db.py seed_data.py
```

### 健康检查

```bash
curl http://127.0.0.1:8000/health
```

## 数据库表与字段注释

ORM和初始化脚本均包含中文注释。已有26张表的数据库可执行[注释更新脚本](../sql/postgresql/update_table_comments.sql)补齐注释，该脚本可重复运行，只修改元数据，无需重建表。

## Agent与Checkpointer生命周期

FastAPI通过`app/core/lifespan.py`管理资源：启动时补建业务表，连接`PSYCOPG_DATABASE_URL`，执行`AsyncPostgresSaver.setup()`初始化框架存储表，再创建需求分析Agent；停止或启动失败时关闭HTTP客户端与PostgreSQL连接。模块导入不再建表或创建Agent。

已初始化的对象保存在`app.state.checkpointer`和`app.state.requirement_agent`。路由中可使用`Depends(app.core.dependencies.get_requirement_agent)`或`get_checkpointer`取得当前应用实例的资源，不要在每次请求里重新创建。

调用时必须传入稳定的会话标识：

```python
from app.agents.require_agent import analyze_requirement

# agent由当前请求的Depends(get_requirement_agent)取得。
result = await analyze_requirement(
    agent,
    "请根据以下需求想法编写产品设计文档：……",
    thread_id="requirement:42:product_design:session-1",
)
```

同一thread_id保留对话状态，不同需求/节点/会话使用不同标识。重启后可以从PostgreSQL读取已保存状态。启动仅创建客户端，不调用模型；缺少必要配置或数据库不可用时启动失败，不保留不可用的Agent实例。测试时应启用ASGI lifespan，例如使用TestClient上下文管理器。

## 智能问数

[接口说明与前端示例](../doc/智能问数接口说明.md)覆盖会话、消息、轮询和重试。本机启动后可查阅 [Swagger](http://127.0.0.1:8000/docs) 或 [OpenAPI JSON](http://127.0.0.1:8000/openapi.json)，按标签“智能问数”筛选。启动时 ORM 自动补建两张表，也可由库所有者先执行[增量脚本](../sql/postgresql/create_data_qa.sql)。

登录中间件须在身份验证通过后写入 `request.state.user_id`，使用稳定的整数或不超过 128 字符的字符串。当前项目未提供登录中间件。未注入有效身份时所有问数接口均返回 401，不接受请求头或请求正文直接指定身份。

[LangGraph 主图](app/agents/data_qa/graph.py)在应用启动时编译一次。[路由](app/agents/data_qa/router.py)按注册顺序匹配，选中一个节点执行。扩展节点优先，其次是需求分析 `requirement`，最后由通用问答 `general` 处理。图的输入和输出见 [ChatState](app/agents/data_qa/state.py)。

[内置节点](app/agents/data_qa/agent.py)使用[通用问数提示词](app/agents/data_qa/sys_prompt.md)或调用[需求分析 Agent](app/agents/require_agent/)。两者共用[模型客户端](app/agents/common/chat_model.py)。需求分析在问数中只回传文本，不创建需求任务。问数历史从业务表读取，模型输入最多包含最近 20 组完整问答和 32000 个历史字符，页面详情仍返回全部历史。

### 新增业务 Agent

1. 在 `app/agents/` 下新建业务目录，在 `agent.py` 中实现能力，通过 `__init__.py` 提供调用入口。按需添加专用提示词、工具和结构化输出模型。
2. 按[公共协议](app/agents/common/contracts.py)实现同步匹配函数和异步回复函数。匹配函数接收 `AgentInput`，只读本轮提问、历史和会话 ID。回复函数接收同一输入，返回非空纯文本。
3. 在 [lifespan.py](app/core/lifespan.py) 构建图时传入 `extra_nodes`。[注册表](app/agents/data_qa/registry.py)校验节点名，拒绝重名、保留名称和超过 64 个字符的名称。名称会写入消息记录，应保持稳定。

以下示例假设指标 Agent 已提供 `matches_metric` 和 `answer_metric`。可运行的测试示例见 [test_data_qa.py](tests/test_data_qa.py)。

```python
from app.agents.common import AgentNode
from app.agents.data_qa import build_data_qa_graph

node = AgentNode(name="metric", matches=matches_metric, reply=answer_metric)
app.state.data_qa_graph = build_data_qa_graph(model, agent, extra_nodes=[node])
```

### 生成超时

问数使用 FastAPI 进程内后台任务，模型调用超时为 120 秒。进程异常退出后，未完成消息超过 130 秒在接口中按失败返回，用户可原位重试。任务不会在重启后自动重新执行。

## 需求文档结构化生成

创建需求接口会自动生成产品设计草稿，负责人和业务背景可不填。三个节点使用统一章节模板构建严格Pydantic输出，通过`POST /api/v1/requirements/{id}/nodes/{code}/generate`生成或重写，生成结果写入draft_sections，不自动提交或审批。输入资料、最新草稿、退回意见与版本信息共同传给Agent。

Checkpointer按需求、节点和上游文档版本保存会话；同版本重新生成保留记忆，上游版本变化时开启新会话。结构化模型类型已显式注册到Checkpoint序列化器，重启后可恢复。模型调用在数据库事务外执行，完成后检查revision再保存，避免覆盖并发修改。失败信息与thread_id保存在requirement_event中；服务中断的生成需用户重新发起，不提供后台队列恢复。

### 精简文档模板V2

当前三个节点各3章：产品为需求目标/需求范围/功能流程，技术为实现方案/数据与接口设计/影响与风险，验收为验收范围与准备/验收条目/通过标准。验收条目为编号、验收项、操作步骤、预期结果四列。

旧草稿读取时兼容合并，保存或提交后使用精简结构；已提交历史版本不改写。Checkpoint显式注册旧/新结构化类型，V2生成使用format-2会话范围，同一范围内继续保留记忆。

## REQ-000007 登录与用户管理

联调契约与表结构见 [账号体系文档](../docs/tech/REQ-000007/表结构与接口.md)。所有业务 API 现在要求 `Authorization: Bearer <token>`，注册和登录公开，用户管理仅管理员可用。未接入登录的旧前端将收到 401；本次不修改前端。

部署时先执行 `.venv/bin/python init_db.py` 创建表，再执行 `.venv/bin/python bootstrap_admin.py`，安全输入管理员初始密码。也可通过部署环境变量 `BOOTSTRAP_ADMIN_PASSWORD` 注入，不要写入仓库。重复执行不会重置已有管理员；初始化应在对外开放注册之前完成。

专项验证：`.venv/bin/python -m unittest tests.test_auth -v`。用例只写独立 PostgreSQL schema，覆盖登录锁定、会话撤销、管理员权限、注册唯一性及并发。
