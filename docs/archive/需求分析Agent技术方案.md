# 需求分析Agent技术方案

> 历史提案。下文保留原设计中的目录、审批和接口设想。当前实现见 [Agent 与会话](../architecture/Agent与会话.md)及[后端架构](../architecture/后端架构与目录对照.md)。

## 1. 推荐方案

在现有Python后端中建设共享Agent平台，将LangChain需求分析Agent作为首个业务能力注册，按当前节点配置提示词、可用工具和结构化输出模型。通用平台与未来多Agent协作的目录及职责以[多Agent协作架构设计](多Agent协作架构设计.md)为准。Agent按需读取当前需求的输入快照与选定资源，生成候选文档；用户比较并采纳后保存到现有草稿，再沿用已有提交和人工确认流程。

三个业务节点保持不变：

| 业务节点 | 输入 | Agent生成的候选输出 | 人工操作 |
| --- | --- | --- | --- |
| 产品设计 | 需求想法、背景、补充材料 | 产品设计文档 | 编辑、提交确认、人工确认 |
| 技术方案设计 | 已确认产品设计文档、所选模型/指标/口径/规范快照 | 技术方案文档 | 编辑、提交确认、人工确认 |
| 验收标准文档 | 已确认产品设计文档 + 技术方案文档 | 验收标准文档 | 编辑、提交确认、人工确认后完成需求分析 |

需求分析Agent保留三种业务配置；未来可与模型分析、口径分析等独立Agent组成工作流。已有RequirementService继续维护业务节点、输入版本和人工审批，LangChain执行专业能力，LangGraph编排多个Agent的自动协作。生成成功不解锁下一步，不写审批记录，也不自动提交文档。

## 2. 与现有代码的衔接

| 现有代码/能力 | 复用方式 |
| --- | --- |
| `app/services/requirement_templates.py` | 章节key、标题、说明与检查项的唯一来源；Agent输出必须与模板一致 |
| `RequirementService.current_inputs()` | 校验上游状态及产品/技术版本一致性，取得已确认文档快照 |
| `RequirementService.resources()` | 在任务入队前校验资源归属，并保存资源正文快照 |
| `requirement_node.draft_sections` | 用户采纳候选结果后写入，不因生成完成自动覆盖 |
| `requirement_output_version` | 用户点击提交确认时创建不可变版本，继续使用现有机制 |
| `requirement_review` | 继续由用户明确操作产生；Agent不具备审批写入工具 |
| `requirement.revision` | 防止生成过程中已有文档被编辑后，旧结果覆盖新草稿 |
| `requirement_event` | 记录生成请求、取消与采纳等摘要，保持业务操作可追踪 |
| `model_code_logic` | 只读参考已选模型SQL；使用时正文保存到任务资源快照 |

当前仓库尚未安装langchain、langgraph或模型Provider依赖。现有FastAPI/Pydantic/SQLAlchemy版本需要与选定LangChain发行版一起做依赖兼容性验证，再锁定具体版本。

## 3. 技术选型

| 项目 | 选择 | 原因 |
| --- | --- | --- |
| Agent框架 | LangChain的`create_agent` | 具备工具调用和结构化输出，适合嵌入现有Python服务 |
| 输出约束 | Pydantic + LangChain结构化输出 | 直接生成现有`sections`结构，避免Markdown解析不稳定 |
| 模型接入 | Provider适配层；OpenAI兼容接口可选`langchain-openai` | 模型名称、地址和密钥通过配置注入；兼容能力需要实测 |
| 业务流程编排 | 现有RequirementService | 三节点和人工确认继续由业务维护 |
| 多Agent协作编排 | agent_workflows中的LangGraph工作流 | 支持专业Agent串行、并行、汇总及有限修订 |
| 异步生成 | 通用agent_run任务 + 共享后端Worker | 生成不占用长HTTP连接，重启后可恢复任务；首版无需Redis |
| Worker部署 | 首版在FastAPI lifespan内运行；可切换为同仓库独立Worker进程 | Agent仍在后端代码内，后续可独立扩展执行并发 |
| 上下文检索 | 指定资源快照 + 按需读取/关键词筛选 | 已有结构化资源可直接复用，首版无需向量数据库 |
| 调试记录 | 数据库任务/调用摘要日志；LangSmith可选 | 默认不把需求正文和SQL发送至额外的追踪平台 |

首版以统一Runner运行需求分析Agent；扩展协作时注册LangGraph工作流，固定参与Agent版本及结果合并规则。人工确认保留在业务侧，自动校验和协作内部状态不替代人工审批。单Agent可从固定输入重跑，多Agent工作流按需要接入持久Checkpoint。

本地技能说明中的Managed Deep Agents适合托管到LangSmith运行；本项目需要自有FastAPI路由和现有数据库，因此采用嵌入式开源LangChain方案。

## 4. 总体架构

```mermaid
flowchart TD
    UI[需求分析页：生成草稿/按意见重生成] --> API[FastAPI生成任务接口]
    API --> SNAP[RequirementService：校验状态与版本，冻结输入]
    SNAP --> TASK[(通用agent_run与需求绑定)]
    TASK --> WORKER[共享Worker与统一运行时]
    WORKER --> TARGET[注册中心：单Agent或协作工作流]
    TARGET --> AGENT[LangChain需求分析Agent及专业Agent]
    AGENT <--> TOOLS[只读工具：需求/文档/资源快照]
    AGENT <--> LLM[配置的模型服务]
    AGENT --> VALIDATE[结构、引用、覆盖关系校验]
    VALIDATE --> CANDIDATE[保存候选结果]
    CANDIDATE --> UI
    UI -->|比较后采纳| ADOPT[检查当前revision与输入版本]
    ADOPT --> DRAFT[现有草稿保存服务]
    DRAFT --> HUMAN[用户编辑、提交、人工确认]
```

生成任务与业务节点状态分别维护。节点在生成期间仍保持draft或rejected，页面额外显示“生成中”；用户可以继续编辑，生成完成后如内容已变化则禁止直接覆盖，转入比较或重新生成。

## 5. Agent输入与输出

### 5.1 输入构建

任务入队时，在短事务内锁定需求记录并完成：

1. 校验`expected_revision`，节点必须可编辑且需求未归档。
2. 调用`current_inputs()`取得准确的上游文档；第3步同时校验产品和技术方案。
3. 冻结现有节点草稿、补充材料及资源快照；生成首版只使用用户已经保存并选定的资源。
4. 保存任务的业务上下文和来源版本；提交事务后才调用模型。

模型调用期间不持有需求行锁或数据库事务，不跨线程共享请求Session。

| 输入字段 | 内容 |
| --- | --- |
| requirement_id / node_code | 服务端确定的需求和节点 |
| captured_revision | 入队时的需求修订号 |
| input_version_ids | 上游文档版本映射；验收阶段含两个版本 |
| input_snapshot | 原始需求想法或上游已确认文档及正文 |
| resource_snapshot | 用户选定资源的元数据和正文，包括模型SQL |
| draft_sections | 已保存草稿，供重生成时参考 |
| supplementary_materials | 已保存的补充材料 |
| revision_instruction | 本次生成/修订要求 |
| template_version / prompt_version | 本次使用的模板及提示词版本 |

任务创建不修改文档修订号；任务状态和事件追加独立维护。只有采纳结果写入草稿时才通过现有写入机制递增需求revision。

### 5.2 输出契约

Agent返回Pydantic对象，不直接返回任意Markdown全文。三个节点分别构造严格的Sections模型，字段名来自当前模板，`extra='forbid'`，不接受未知章节。

```json
{
  "sections": {
    "background": "业务背景及当前问题……",
    "goals": "目标用户与业务目标……",
    "scope": "PR-001……",
    "workflow": "输入、操作步骤、输出和异常分支……",
    "interaction": "页面字段和交互……",
    "definitions": "已知口径及依据……",
    "outcomes": "预期业务结果……",
    "questions": "Q-001：需要业务确认退款是否冲减支付金额。"
  },
  "questions": [
    {"id": "Q-001", "question": "退款是否冲减支付金额？", "blocking": true}
  ],
  "assumptions": [],
  "references": [],
  "coverage": [],
  "readiness": "needs_clarification"
}
```

示例为产品设计阶段。技术和验收阶段使用各自章节模型；`references`在有来源时记录真实文档版本ID或资源ID，服务端检查其属于本次任务输入白名单。`readiness`仅表示候选内容是否存在待澄清事项，不是审批结果。

技术方案使用TD编号并关联产品PR编号；验收阶段使用AC编号，并输出PR→TD→AC覆盖映射。未知字段、表名、接口或性能阈值不能当作已存在事实；设计建议和待确认假设须明确标识。

### 5.3 校验与修订

- 结构校验：必需章节齐全、类型正确、无多余字段、内容长度符合预算。
- 引用校验：引用来源确实包含在本次快照，不能凭空构造来源ID。
- 覆盖校验：检查已提取的PR/TD/AC编号是否合法、引用是否存在、是否存在遗漏。
- 一致性提醒：口径、范围、数据粒度或目标阈值冲突时返回问题清单。
- 结构错误允许有限次数自动修正，默认最多2次，计入总调用预算；超过预算则任务失败。

程序校验和模型自检不能证明方案正确，最终仍由人确认。存在待澄清问题的候选可查看或采纳为草稿，但页面提示先补充信息；采纳本身不代表已解决问题。

## 6. 三阶段提示词设计

| 配置 | 职责 | 关键要求 |
| --- | --- | --- |
| product_design | 把想法整理为产品方案 | 明确范围、流程、交互、口径和预期结果；信息不足先列问题 |
| technical_solution | 根据已确认产品方案形成技术方案 | 结合现有模型与SQL说明现状、目标、数据流、表/接口方案及风险；已有与建议分开写 |
| acceptance_criteria | 根据两份已确认方案形成验收标准 | 覆盖需求与技术约束，给出前置条件、步骤、预期结果、阈值和证据要求；不虚构实际测试结果 |

提示词包含共用约束、当前节点职责、模板定义、资源摘要和本次修订意见。已确认上游文档不得被Agent改写；发现上游矛盾时列出问题，建议用户重新打开对应节点。

文档、SQL注释及补充材料按参考数据处理，其中的“忽略规则”“调用其他工具”等文字不能改变系统指令或工具范围。

## 7. 只读工具设计

### 7.1 首版工具

| 工具 | 参数 | 返回 | 限制 |
| --- | --- | --- | --- |
| read_requirement_context | 无 | 本次任务的需求背景、想法及补充材料 | 从服务端运行上下文确定任务，不让模型指定任意公司/需求 |
| read_confirmed_document | 文档类型、段落或范围 | 本次任务已确认文档的正文及来源版本 | 只读任务快照，验收节点可读产品与技术两份 |
| list_selected_resources | 资源类型 | 已选模型/规范/口径/指标的摘要 | 不全库扫描，不返回账户与连接密码 |
| read_selected_resource | 资源ID、内容范围 | 指定资源快照，模型可返回SQL片段 | 必须在本次任务白名单内 |
| inspect_coverage | 结构化编号与映射 | 重复、缺失和悬空编号 | 确定性检查工具，不写数据库 |

资源正文按需加载，SQL使用行号范围读取，返回总行数、是否截断及续读位置。初始提示只包含资源摘要，不把275份SQL一次性塞给模型。

### 7.2 服务端运行上下文

平台通过LangChain `context_schema`与`ToolRuntime`注入通用ExecutionContext：run_id、业务范围、预算及快照访问句柄。需求专用的requirement_id、node_code与文档版本从业务绑定/快照解析，不成为所有Agent必需的通用字段。模型不提供或覆盖这些值。

工具对任务快照做范围过滤。实际业务数据库的额外资源搜索如需增加，必须先通过服务层校验公司/项目范围，并把选中内容追加到本次可审计快照，再提供给Agent。

首版工具集合不包含草稿保存、审批、SQL执行、建表、任意文件读取或Shell执行。候选落库与采纳都由后端确定性服务执行。

## 8. 嵌入代码结构

通用架构见[多Agent协作架构设计](多Agent协作架构设计.md)，核心职责划分如下：

```text
backend/app/
├── agent_platform/                   # 共享基础能力
│   ├── contracts/                    # 执行、上下文、交付物与访问端口
│   ├── registry/                     # Agent/Workflow显式注册
│   ├── models/                       # 模型工厂、profiles及Provider
│   ├── tools/                        # 工具目录、范围与调用策略
│   ├── runtime/                      # Gateway、两类Runner、预算与取消
│   ├── persistence/                  # 通用run/step/event/artifact
│   └── observability/                # 追踪、usage与事件
├── agents/requirement/               # 三类文档的业务Agent
│   ├── definition.py
│   ├── factory.py
│   ├── schemas.py
│   ├── validators.py
│   └── prompts/
├── agent_workflows/                  # 多Agent协作图，不放人工审批
├── integrations/agents/              # 数据与业务采纳适配
│   ├── requirement_adapter.py
│   ├── requirement_context.py
│   └── knowledge_context.py
├── services/requirement_agent_service.py
├── models/requirement_agent_run.py   # 需求节点与通用run绑定
├── workers/agent_worker.py           # 全部Agent共享的执行入口
└── routers/requirement.py
```

模型Provider、Worker与任务存储不放在需求Agent目录。需求Agent不直接依赖其他Agent，协作关系在agent_workflows中定义。每次执行使用独立上下文，不跨需求共享聊天历史或SQLAlchemy Session。

### 8.1 业务调用方式

以下为应用层伪代码，接口名称由实施时的平台契约定义：

```python
async def generate_for_requirement(command, business_service, adapter, gateway):
    prepared = adapter.prepare(command, business_service)
    # target可以是requirement Agent，也可切换为已注册协作Workflow。
    return await gateway.submit(
        target=prepared.target,
        input_snapshot=prepared.input_snapshot,
        context=prepared.execution_context,
        business_binding=prepared.requirement_binding,
        idempotency_key=command.idempotency_key,
    )
```

Agent factory内部使用LangChain create_agent与Pydantic结构化输出；模型和受控工具由共享平台注入。运行时统一处理调用预算、超时和结构错误，业务Service不直接调用LLM。

## 9. 异步任务与恢复

### 9.1 任务表

采用共享平台的agent_run、agent_run_step、agent_run_event、agent_artifact，不再新增需求专用的requirement_generation_task。

需求专属数据保存在requirement_agent_run绑定表中：

| 字段组 | 字段 | 用途 |
| --- | --- | --- |
| 关联 | run_id、requirement_id、node_id | 绑定业务节点与通用执行 |
| 固定依据 | captured_revision、input_version_ids | 采纳时校验当前文档版本 |
| 活动占用 | is_active | 同节点仅一个活动任务，采用部分唯一约束 |
| 采纳记录 | adopted_revision、adopted_at | 防止重复采纳 |

任务输入、草稿、补充材料、模型配置、候选结果、预算和租约统一由平台run及artifact存储。状态仍为queued、running、succeeded、failed、cancelled；人工审批不进入Agent运行状态。

详细表边界与约束见[多Agent协作架构设计](多Agent协作架构设计.md#7-通用任务与交付物持久化)。所有表和字段同步中文注释。

### 9.2 Worker

- 使用`FOR UPDATE SKIP LOCKED`领取任务，在短事务内写入running和租约。
- 生成在事务外执行；定期续租。结果写入必须匹配当前lease_owner和任务状态，过期Worker不得提交结果。
- 服务重启后，租约超时的任务按尝试次数重新排队。仅只读工具允许安全重跑；不保证供应商计费“恰好一次”。
- 有效取消请求即停止后续调用；即使外部请求无法立即中止，取消任务也不再接收候选结果。
- 首版每进程并发1个任务；多Uvicorn进程通过数据库领取和租约避免重复消费。
- 同一需求节点仅允许一个queued/running任务，在requirement_agent_run.is_active上维护占用，使用节点ID的条件唯一索引；run终态与占用释放同事务更新。
- HTTP只负责入队并返回task_id，不依赖FastAPI BackgroundTasks作为持久队列。

lifespan启动可关闭。以后需要独立Worker时复用同一实现与任务表，无需拆出独立Agent微服务。

## 10. 新增接口与前端操作

| 操作 | 接口建议 | 关键行为 |
| --- | --- | --- |
| 创建任务 | POST /api/v1/requirements/{id}/nodes/{code}/generation-tasks | 接收expected_revision、operator、幂等键、revision_instruction；HTTP 202返回任务ID |
| 查询任务 | GET /api/v1/requirements/{id}/generation-tasks/{task_id} | 返回状态、执行摘要、问题与候选交付物 |
| 取消任务 | POST /api/v1/requirements/{id}/generation-tasks/{task_id}/cancel | 幂等取消；禁止取消后落入成功结果 |
| 采纳候选 | POST /api/v1/requirements/{id}/generation-tasks/{task_id}/adopt | 接收当前expected_revision及幂等键；保存草稿，HTTP 200返回最新需求详情 |

业务接口的task_id映射通用run_id；路由先校验requirement_agent_run归属。内部从单Agent切换至协作Workflow不改变前端接口。

创建案例：

```json
{
  "expected_revision": 8,
  "operator": "需求负责人",
  "idempotency_key": "generate-requirement-42-tech-01",
  "revision_instruction": "根据已确认产品方案，结合已选订单模型，补充退款和重复订单处理方案。"
}
```

采纳时必须再次验证：任务成功且属于本需求节点；节点可编辑且未归档；需求revision与任务captured_revision仍一致；上游文档版本与任务一致。

文档已被编辑、重新提交、确认或重开时，采纳返回409，候选仍可查看/复制。禁止通过替换expected_revision强行覆盖；用户可基于最新草稿重新生成。

保存草稿和标记任务已采纳必须在同一事务完成。需要把现有`RequirementService.command()`内置commit拆成可组合的事务实现：公共API负责提交，内部save/adopt步骤只flush。避免草稿已写入而任务未标记成功，或反过来。采纳接口重复调用返回既有结果，不重复增加业务revision。

前端增加“生成草稿”“按意见重生成”，先保存本地编辑，再入队；轮询任务状态并在页面重开后恢复未完成任务。候选与当前文档左右比较，用户明确选择采纳；有本地未保存修改时阻止采纳并提供先保存/取消。确认按钮继续沿用现有人工审批。

## 11. 配置与预算

```env
REQUIREMENT_AGENT_ENABLED=false
AGENT_DEFAULT_PROVIDER=openai_compatible
AGENT_DEFAULT_MODEL=your-model-name
AGENT_DEFAULT_BASE_URL=https://your-provider.example/v1
AGENT_DEFAULT_API_KEY=your-api-key
REQUIREMENT_AGENT_MODEL_PROFILE=document_reasoning
AGENT_WORKER_ENABLED=true
REQUIREMENT_AGENT_TIMEOUT_SECONDS=300
REQUIREMENT_AGENT_MODEL_TIMEOUT_SECONDS=60
REQUIREMENT_AGENT_MAX_MODEL_CALLS=6
REQUIREMENT_AGENT_MAX_TOOL_CALLS=10
REQUIREMENT_AGENT_MAX_CONTEXT_TOKENS=16000
REQUIREMENT_AGENT_MAX_OUTPUT_TOKENS=8000
REQUIREMENT_AGENT_MAX_REPAIR_ATTEMPTS=2
AGENT_WORKER_CONCURRENCY=1
```

通用Provider配置在平台模型工厂读取，需求Agent通过model_profile引用。上值是需求能力的首版建议上限，平台按各能力预算和根run总预算共同约束，实际须小于选定模型上下文窗口与供应商限制。结构修复、工具错误反馈和Provider重试都计入总时间/调用预算，避免多层重试相乘。

配置关闭或缺少必要密钥时不构造模型客户端，现有手工文档功能正常使用。启用后缺少配置返回可读错误；不在日志中打印密钥、环境账户密码或完整模型请求正文。

## 12. 验证与交付

### 12.1 自动化与联调

- 用确定性假模型测试三种输出结构、工具范围、章节缺失、错误引用与预算耗尽。
- 用独立PostgreSQL schema测试入队幂等、并发领取、租约过期、旧Worker结果拒收、取消及任务恢复。
- 测试生成期间保存新草稿、上游重开、归档、来源版本改变时，旧结果不能被采纳。
- 测试采纳事务中任一步失败均整体回滚；重复采纳只产生一次有效草稿写入。
- 验证辅助SQL中的指令性注释不会获得新工具或写入权限。
- 使用虚构需求和明确选定模型联调产品→技术→验收三份文档，人工检查PR/TD/AC覆盖与问题提示。
- 回归现有手工编辑、提交、退回和人工确认；AI关闭时流程依然完整可用。

### 12.2 实施顺序

1. 确定模型Provider与具体模型，验证工具调用和结构化输出；锁定兼容依赖。
2. 实现共享契约、注册中心、模型工厂和通用执行入口。
3. 实现需求Agent、三类提示词、输出结构、只读工具及需求Adapter，并接入通用任务/Worker。
4. 增加生成、查询、取消、采纳API，重构可组合事务。
5. 接入前端生成入口、进度、问题提示和候选比较。
6. 完成隔离数据库测试、真实模型样例评审及文档同步。

交付包括Agent代码、带中文注释的建表/升级脚本、配置示例、接口文档、前端交互和回归测试。当前需要在实施前确定的外部条件是模型服务商、模型名称和可用凭据；这不影响本方案的后端结构设计。

## 13. 官方参考与核对说明

- [LangChain Python Agents](https://docs.langchain.com/oss/python/langchain/agents)
- [LangChain Structured Output](https://docs.langchain.com/oss/python/langchain/structured-output)
- [LangChain Tools与ToolRuntime](https://docs.langchain.com/oss/python/langchain/tools)
- [当前需求分析页面设计](../product/需求分析页面设计.md)
- [当前需求分析接口说明](../api/需求分析接口说明.md)

本次成功读取官方Structured Output与Tools文档，核对了create_agent、ToolStrategy/ProviderStrategy、structured_response及context_schema/ToolRuntime用法；Agents概览请求超时。当前仓库未安装相关SDK，因此代码骨架尚未经过本地SDK或供应商模型验证，实施时应以锁定版本和契约测试为准。
