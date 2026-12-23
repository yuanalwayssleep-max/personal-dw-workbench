# Agent 与会话

[后端启动](../../backend/README.md) · [代码结构](后端架构与目录对照.md) · [开发工作台](../operations/开发工作台.md)

## 模型与检查点生命周期

FastAPI 通过 [lifespan](../../backend/app/core/lifespan.py) 管理资源。启动时只读校验主业务库、工作台、独立任务库和检查点，全部通过后才启动任务恢复并创建 Agent。`AsyncPostgresSaver.setup()` 仅由[检查点部署脚本](../../backend/app/core/checkpoint_schema.py)调用。停止或启动失败时关闭后台任务、HTTP 客户端与 PostgreSQL 连接。部署前先执行[主库升级](../../sql/postgresql/README.md#主业务库升级)。

应用通过 `app.state.orchestrator_agent` 共享主 Agent，通过 `app.state.checkpointer` 保存检查点资源。路由使用 `Depends(get_orchestrator_agent)`，工作台和独立任务服务复用同一个实例。子 Agent 在应用启动时装配，业务路由不再直接取得需求分析 Agent。

## Agent 架构图

[主图构建](../../backend/app/agents/orchestrator_agent/agent.py)在编译后生成一份[架构快照](../../backend/app/agents/orchestrator_agent/architecture.py)，只存放在本次应用实例的主 Agent 中。提取异常时记录异常类型，原有调度继续工作。登录后通过 `GET /api/v1/agents/architecture` 读取，要求 `model_log.read`。返回生成时间、节点和连线，不包含模型配置、提示词、消息和执行对象。未生成快照时接口返回 503。

实线表示主 Agent 派发任务，虚线表示执行能力。节点详情列出编译图中的可选问答路径。工作台设计、编码、回归和部署使用受控调度。架构图按入口标明回归和部署的适用场景。显示的能力覆盖当前部署的代码，实际操作仍受权限、项目配置和执行环境限制。

通过 `extra_nodes` 注册的问答扩展会随下一次启动出现。可在 [AgentNode](../../backend/app/agent_engine/contracts.py) 填写公开展示的 `display_name`、`description` 和 `tools`，未填写名称时显示节点编码。新增图外受控任务时，同时更新调度声明、架构映射和[架构测试](../../backend/tests/test_agent_architecture.py)。页面按需读取，无需轮询或调用模型。

## 主 Agent 如何派发和复核

业务服务先确认权限，冻结本轮输入并绑定用户、项目和业务来源。服务端构造任务，再调用 [Orchestrator.run](../../backend/app/agents/orchestrator_agent/dispatch.py)。任务类型、入口和节点由后端选择。前端请求、提示词和附件均不能注册子 Agent 或授予执行权限。

| 业务入口 | 内部任务 | 主 Agent 的处理 |
| --- | --- | --- |
| 智能问答 | `Conversation` | 普通问题交给问答图逐步规划。附件限定为无工具问答，只有用户原文能触发显式代码命令。 |
| 工作台设计 | `DesignTask("workbench", …)` | 把产品、技术、验收或历史分析节点映射到文档类型，复核后返回报告。有阻塞问题时保留问题并返回 `blocked`。 |
| 工作台编码、独立代码任务 | `CodingTask` | 只接受 `workbench` 或 `agent_task`，必须配套由后端创建的 `CodeRuntime`。检查摘要、文件操作结果和修改标记。 |
| 工作台测试、独立任务回归 | `ReleaseTask(…, "regression")` | 派发给[回归与发布 Agent](../../backend/app/agents/release_agent/agent.py)。工作台核对单测版本和回归前后的代码树，独立任务只交付补丁。 |
| 工作台上线发布 | `ReleaseTask("workbench", "deploy")` | 仅接受本轮明确确认。核对最新通过回归的版本、仓库与目标，再按顺序部署、健康检查。 |

固定设计节点由后端按授权直接派发，规划阶段调用模型 0 次。工作台设计由需求分析 Agent 先生成文档，再由主 Agent 调用同一模型[复核文档内容](../../backend/app/agents/orchestrator_agent/design_supervisor.py)。一次通过时，子 Agent 和主 Agent 各请求 1 次。复核仅能通过或给出当前文档的修改意见，不能更换节点、授权工具或进入发布流程。

[受控任务规则](../../backend/app/agents/orchestrator_agent/controlled.py)先检查结构、占位符、空字符和工作台文档长度。未通过时直接退回。工作台有明确阻塞问题时保留问题并结束本轮，跳过模型复核。规则退回和内容复核退回共享一次重做机会。每次派发有独立子执行编号。连续不合格、复核请求失败或复核结论不合规时停止，业务服务保留旧版本。代码任务不自动重放，Git 差异、单元测试、发布审批与任务恢复仍由业务服务处理。运行对象、配置和回调不写入图状态。

在 `uvicorn.error.workbench` 中按 `agent_review` 和 `trace_id` 查询受控复核日志。每条记录关联 `child_run_id`、入口、节点和结论（`accept`、`revise`、`reject`、`blocked`）。子 Agent 返回结果后，主 Agent 可以退回该结果。子执行成功本身不代表文档已入库或代码已通过测试。

### 调用权限与追踪

- 只有主 Agent 可以派发子 Agent。[执行上下文](../../backend/app/agent_engine/context.py)分别管理身份、线程和本次动作。仅有 `thread_id`、`trace_id` 或 `supervision()` 创建的追踪上下文无法启动子 Agent。
- [图调用](../../backend/app/agent_engine/engine.py)、对话节点、文档生成、编码循环和文件工具在执行前校验授权。代码咨询仅能回答问题。操作文件需要主 Agent 派发编码任务并提供业务服务授权的工作区。
- 派发结束、失败或取消后，复制到异步任务的旧授权也会失效。`/code_agent` 提交的后台任务保留原问答的追踪和线程策略，通过 `Orchestrator.run(CodingTask(...), runtime=...)` 重新取得编码权限。
- [边界测试](../../backend/tests/test_agent_boundaries.py)检查应用与脚本的依赖，并覆盖直接调用、子 Agent 越权和过期授权。这里的检查用于防止应用内部误调用，执行用户项目代码仍需沙箱隔离。

### 由调用入口选择是否持久化

业务代码通过[主 Agent 调度入口](../../backend/app/agents/orchestrator_agent/dispatch.py)调用。入口校验业务归属后在服务端分配 `thread_id`。新入口默认省略该参数，主图、子图和异步派生任务均不读写 Checkpoint。空白字符串视为无效编号。业务消息、任务状态及模型调用统计独立保存。

```python
from app.agents.orchestrator_agent import Conversation, DesignTask

# 临时调用，复用已编译的图，不读写检查点。
result = await orchestrator.run(Conversation(state))

# 需要保留的问答，由已有入口按回复尝试生成线程编号。
result = await orchestrator.run(Conversation(state, thread_id=reply_thread))

# 工作台从已授权的节点快照构造任务，不向客户端开放通用调度接口。
report = await orchestrator.run(DesignTask("workbench", "product", prompt, design_thread))
```

- 父级决定整次调用的持久化策略。子 Agent 继承父线程，不能自行切换编号，也不能把关闭的持久化重新打开。使用 `checkpoint_ns` 隔离子图，保持根图最终答复可读。
- 现有智能问答、需求生成、工作台设计和代码任务入口继续分配编号。需求自动流水线共用一次主执行追踪，每个文档节点仍使用独立的业务线程。单独发起的代码任务沿用独立线程。从问答派生的代码任务使用父线程下的 `code:task:<任务ID>:<运行轮次>` 命名空间，任务业务记录保留在任务库。
- 通过 [checkpoint_thread](../../backend/app/agent_engine/context.py) 在当前调用范围内继承策略。LangGraph 图按次传入配置，禁止就地修改共享图的 `checkpointer`。模型调用追踪继续使用 `run_id` 和 `request_id`，不得用它们代替业务线程编号。
- 关闭单次持久化不改变应用启动行为。现有业务入口仍依赖 PostgreSQL Checkpointer，启动及关闭流程保持不变。

## 首页 AI 交互概览

登录后调用 `GET /api/v1/dashboard/ai-overview?period=7d`。可选 `today`、`yesterday`、`7d`（默认）、`30d`，按北京时间自然日统计，近 7 天和近 30 天包含今天。后端只从认证上下文读取用户编号。返回区间汇总 `summary`、逐日数据 `daily_trend`、排行 `agent_ranking` 和时间范围及采集起点 `metadata`。

| 指标 | 统计口径 |
| --- | --- |
| 活跃会话、对话轮次 | 从当前用户保留的问答消息统计。每条已受理的用户提问计一轮，按发送日归属。重试原回复沿用该轮。区间内会话去重，删除会话会减少历史会话、轮次和参与轮次。 |
| 活跃 Agent、参与轮次、执行次数 | 按实际开始执行的 Agent 编码去重。一次完整调度记一次主执行，多次规划按实际模型请求分别统计。每次派发子 Agent 单独记一次执行。同一 Agent 参与同一轮多次只记一次参与。独立执行的任务没有关联提问时只计执行和用量。 |
| 模型请求、Token | 按实际请求发起时间统计，包含失败和 SDK 重试。流式返回取最后一份完整用量。只加输入和输出。部分缺失返回已知合计及 `missing_usage`，全部缺失返回空值。删除会话不删除历史执行和模型用量。 |
| 模型调用失败次数 | 排行中的 `failed_model_calls` 按 Agent 统计所选时段内发起、状态为 `failed` 的模型请求。每次失败计一次，重试成功仍保留之前的失败次数。已取消、进行中和成功但缺少 Token 用量的请求均不计入。 |

同一提问可同时计入多个子 Agent 的参与轮次，各方轮次不能相加推算主 Agent 轮次。例如同一轮派发两次需求分析和一次代码咨询，主 Agent、需求分析和代码咨询各参与一轮，执行次数分别为 1、2、1。历史记录保留原统计口径。

`t_agent_run` 的根 `run_id` 对应检查点元数据的 `trace_id`，子执行通过 `parent_run_id` 关联根。`agent_run_id` 标识生成检查点的执行。问答提交的后台代码任务继承提交时的根编号，主执行成功表示提交成功，实际开发结果以后台任务状态为准。

采集覆盖问答、独立需求生成、工作台和独立代码任务，排除定时任务。新入口在鉴权后绑定 `capture_usage`，用 `source` 关联业务来源，通过[主 Agent](../../backend/app/agents/orchestrator_agent/dispatch.py)统一派发。FastAPI 的 `BackgroundTasks` 通过 `recorded_background` 传递身份。统计表不保存提示词、对话正文、密钥或工具参数。

采集起点采用主库版本 `20261223_01` 的登记时间。早期的执行和用量不回填。首页根据 `partial_history` 提示覆盖范围。后台通过进程内队列和独立事务异步写入，正常停机时排空。强制终止、队列满或写库失败可能造成缺数，统计故障不阻断业务。

## 各 Agent 的检查点

应用启动时注入同一个 PostgreSQL `AsyncPostgresSaver`。新增记录使用现有 `checkpoints`、`checkpoint_blobs` 和 `checkpoint_writes`，不修改业务表，不回填旧会话。

| 来源 | 线程和命名空间 | 读取内容 |
| --- | --- | --- |
| 调度 Agent | `data-qa:<用户标识摘要>:<会话ID>:<回复ID>:<本次尝试时间>`，根命名空间为空 | 当前提问、最终答复、`agent_name` 和普通问答的规划记录 `supervisor_messages` |
| 设计文档复核 | 沿用文档节点线程，命名空间为 `design_supervisor` | 本轮复核的 `supervisor_messages`，包括脱敏输入输出、主执行编号与请求编号。需求文档仍使用原来的根快照 |
| 通用聊天 Agent | 与调度共用线程，子图命名空间以 `general:` 开头 | 本轮模型收到的历史、问题和模型回复 |
| 需求分析 Agent | 问答子图使用 `requirement:` 命名空间。工作台设计节点使用 `workbench:` 线程 | 结构化提示词、模型及工具消息 |
| 代码开发 Agent | 独立任务 `code:task:<任务ID>:<run_id>`，工作台 `code:workbench:<任务ID>:<开发流水ID>`，问答派生任务在问答线程的任务命名空间 | 系统提示、开发输入、动作、工具反馈与结束摘要。按步骤增量保存，不重放操作 |
| 回归与发布 Agent | 沿用父级追踪，独立派发时不分配线程 | 只执行服务端命令，不请求模型或写入检查点。首页记录执行次数，模型调用次数为 0。命令结果保存在业务执行记录中 |

问答每次尝试使用独立线程，继续从业务表构建上下文。删除会话时按登录用户和会话清理调度及子图记录，丢弃的迟到回复也会清理本次线程。独立代码任务有自己的生命周期，删除问答不会删除代码任务记录。

查看某轮问答时，优先读根命名空间最后一次成功输出，避免把子图收到的历史重复计入对话。用 `saver.aget_tuple(config)` 读取最新状态。代码开发记录需要遍历 `saver.alist(config)`，按 `metadata.step` 升序合并各检查点的 `channel_values.messages`，仅看最后一个检查点只能看到最后一步。检查点包含对话和代码，按敏感业务数据限制访问。以下查询仅列出线程和命名空间，不解析二进制正文。

```sql
SELECT thread_id, checkpoint_ns, count(*) AS snapshots,
       max((checkpoint ->> 'ts')::timestamptz) AS last_saved
FROM checkpoints
GROUP BY thread_id, checkpoint_ns
ORDER BY last_saved DESC;
```

### 按线程查看主 Agent 规划

[监督节点](../../backend/app/agents/orchestrator_agent/supervisor.py)每次规划或复核后，在根图内部的 `supervisor_messages` 追加一条记录。先校验用户对该会话和回复的访问权限，再使用服务端确定的本次尝试线程编号读取最新根快照。最新快照已包含本次尝试的全部已保存决策，遍历历史快照累加会造成重复。

```python
config = {"configurable": {"thread_id": thread_id, "checkpoint_ns": ""}}
snapshot = await saver.aget_tuple(config)
values = snapshot.checkpoint["channel_values"] if snapshot else {}
decisions = values.get("supervisor_messages", [])
```

- `messages` 按系统提示、规划输入、模型可见回复的顺序排列。记录时对常见凭据做脱敏，仍按敏感数据管理。没有收到回复时只保留输入。规划记录不进入用户问答历史和后续模型输入。
- `run_id` 关联主执行。`request_ids` 按发出顺序关联 `t_agent_model_call.request_id`，含 SDK 重试。`request_id` 是最后一次尝试的编号，未采集时为空。每轮规划只保留 SDK 返回的可见回复，不保留各次重试的 HTTP 报文。
- `status` 为 `accepted`（决策有效）、`invalid_decision`（收到回复但校验未通过）、`timeout`（规划超时）或 `model_error`（调用异常）。HTTP 请求成功后也可能出现无效决策。
- 旧快照、附件问答和跳过规划的固定指令可能没有该字段。完成线程压缩后最新根快照仍保留规划记录，删除会话时随线程清理。

## 智能问数

[接口说明与前端示例](../api/智能问数接口说明.md)覆盖会话、消息、轮询和重试。本机启动后可查阅 [Swagger](http://127.0.0.1:8000/docs) 或 [OpenAPI JSON](http://127.0.0.1:8000/openapi.json)，按标签“智能问数”筛选。主库基线升级时 ORM 补建两张表，也可由库所有者先执行[增量脚本](../../sql/postgresql/schema/create_data_qa.sql)。

[认证依赖](../../backend/app/modules/auth/router.py)校验 Bearer 令牌后把用户编号写入 `request.state.user_id`。无有效登录身份时返回 401。前端无需在消息中传用户编号。

[主 Agent 的问答图](../../backend/app/agents/orchestrator_agent/agent.py) 在应用启动时编译一次。普通问答逐步规划、评估和交付，最多执行四步。附件问答沿用无工具分支，显式 `/code_agent` 命令由任务服务处理。固定设计任务复用主 Agent 的执行与追踪上下文，仅在文档生成并通过规则校验后调用复核模型。图的输入和输出见 [ChatState](../../backend/app/agents/orchestrator_agent/state.py)。

[通用问答 Agent](../../backend/app/agents/chat_agent/agent.py) 使用[独立提示词](../../backend/app/agents/chat_agent/sys_prompt.md)，只接收会话历史和当前问题，不注册工具，按本轮子图保存消息。它与[需求分析 Agent](../../backend/app/agents/requirement_analysis_agent/)共用[模型客户端](../../backend/app/agent_engine/llm/model_factory.py)。需求分析在问数中只回传文本，不创建需求任务。问数历史从业务表读取，模型输入最多包含最近 20 组完整问答和 32000 个历史字符，每位用户最多保留一个问答会话，页面自动打开最近 50 条消息，向上分页读取更早记录。

### 附件问答

带附件的请求直接进入无工具的 `attachment_qa` 节点，沿用通用问答提示词、历史裁剪、执行统计和回复轮询。提取文本与图片经 LangGraph 的运行时上下文传递，不将原始附件写入图状态。后续历史仅保留已完成的用户问题与回答，回答中可能引用附件内容。失败后按原提问重新读取附件。

主 Agent、通用问答、需求分析和代码开发统一读取 `DEEPSEEK_MODEL`。问答与工作台设计复用同一模型实例，代码开发通过独立 HTTP 客户端请求同一模型。图片以压缩后的内联数据发送，长边不超过 2048 像素。设置 `QA_IMAGE_INPUT=disabled` 可只传图片名称。图片被拒绝或传输超时时，保留其他文本资料并尝试一次文字回答。单个文档最多截取 8000 字，不进行 OCR。

### 新增问答节点

1. 在 `app/agents/` 下按 `<业务职责>_agent` 命名目录，例如 `requirement_analysis_agent`，在 `agent.py` 中实现能力，通过 `__init__.py` 提供调用入口。按需添加专用提示词、工具和结构化输出模型。
2. 按[公共协议](../../backend/app/agent_engine/contracts.py)实现同步匹配函数和异步回复函数。匹配函数接收 `AgentInput`，只读本轮提问、历史和会话 ID。回复函数接收同一输入，返回非空纯文本。
3. 在 [lifespan.py](../../backend/app/core/lifespan.py) 构建图时传入 `extra_nodes`。[注册表](../../backend/app/agents/orchestrator_agent/registry.py)校验节点名，拒绝重名、保留名称和超过 64 个字符的名称。名称会写入消息记录，应保持稳定。

以下示例假设指标 Agent 已提供 `matches_metric` 和 `answer_metric`。可运行的测试示例见 [test_data_qa.py](../../backend/tests/test_data_qa.py)。

```python
from app.agent_engine import AgentNode
from app.agents.chat_agent import create_chat_agent
from app.agents.orchestrator_agent import build_orchestrator

node = AgentNode(name="metric", matches=matches_metric, reply=answer_metric)
chat_agent = create_chat_agent(model)
app.state.orchestrator_agent = build_orchestrator(chat_agent, agent, extra_nodes=[node])
```

### 生成超时

问数使用 FastAPI 进程内后台任务，模型调用超时为 120 秒。进程异常退出后，回复等待满 130 秒即可原位重试。服务启动时与每 30 秒检查过期回复并写入失败状态。任务不会在重启后自动重新执行。

## 需求文档结构化生成

| 入口 | 触发和保存方式 |
| --- | --- |
| [开发工作台](../operations/开发工作台.md) | 产品设计、技术方案设计、验收标准设计按轮次执行。执行服务保存输入、提示词与输出快照，下载按所选轮次读取。 |

独立需求分析页面及专属接口已下线。工作台由主 Agent 选择文档类型，[节点适配器](../../backend/app/agents/requirement_analysis_agent/nodes.py)构造输入并将审核后的章节转换为报告。[文档模板](../../backend/app/agents/requirement_analysis_agent/templates.py)定义章节和渲染规则，[输出模型](../../backend/app/agents/requirement_analysis_agent/output.py)校验生成结果。

### 模型调用正文

已绑定执行的模型客户端每次 POST 独立编号，包括 SDK 重试。模型管理连通性测试不采集。统计提交后，后台单独脱敏、合并流式消息和工具参数、压缩并写入正文。只处理结构化 JSON 和按行发送 JSON 的 SSE。凭据、附件和隐藏推理字段过滤，失败调用只保留可用输入及错误类型或 HTTP 状态。超限或解析失败的对应正文省略并标记不完整。

默认每次请求与响应合计最多 5 MiB，在途和排队原始正文合计最多 128 条、32 MiB。超过容量时可能只有统计。进程异常退出可能丢失尚未提交的正文。启动时及每隔 24 小时分批清理过期正文，每批最多 500 条。问答清空同步删除关联正文，统计保留。历史调用不回填。
