# 多Agent协作架构设计

> 历史提案。下文保留原设计中的目录、审批和接口设想。当前实现见 [Agent 与会话](../architecture/Agent与会话.md)及[后端架构](../architecture/后端架构与目录对照.md)。
>
> 目标：同一个FastAPI后端可接入多个独立Agent，也可将多个Agent组成协作流程。需求分析Agent是首个业务接入方，复用统一模型、工具、执行、任务与追踪能力。

## 1. 总体原则

后端划分为四个职责边界：**Agent平台、业务Agent、协作工作流、业务集成**。模型配置、任务执行、重试和审计归平台；专业能力归Agent；多个能力如何协作归工作流；公司/项目范围、业务版本和人工采纳归业务服务。

三类对象必须区分：

| 对象 | 示例 | 职责 |
| --- | --- | --- |
| 业务节点 | 产品设计、技术方案设计、验收标准文档 | 用户可见的文档交付与人工确认阶段 |
| Agent | 需求分析、模型分析、口径分析 | 完成某项专业分析，返回结构化结果 |
| 协作工作流 | 技术方案协作分析 | 组织一个或多个Agent的串行、并行、汇总与修订 |

一个业务节点可以调用单个Agent，也可以调用一个协作工作流；两者统一产生候选交付物。技术方案阶段未来加入模型分析Agent，不必增加页面业务节点，也不改变人工确认机制。

## 2. 分层架构

```mermaid
flowchart TD
    UI[需求分析 / 模型管理 / 问题溯源页面] --> DOMAIN[业务API与业务服务]
    DOMAIN --> BRIDGE[业务集成Adapter：校验范围、冻结上下文]
    BRIDGE --> GATEWAY[统一AgentGateway]
    GATEWAY --> REGISTRY[Agent与Workflow注册中心]
    GATEWAY --> RUNS[(通用执行记录、步骤、事件、交付物)]
    RUNS --> WORKER[通用Worker与执行运行时]
    WORKER --> SINGLE[单Agent执行器]
    WORKER --> GRAPH[LangGraph协作执行器]
    GRAPH --> AGENTS[需求 / 模型 / 口径等Agent]
    SINGLE --> AGENTS
    AGENTS --> TOOLS[受控工具目录与业务数据访问端口]
    AGENTS --> MODELS[统一模型Provider与预算控制]
    WORKER --> ARTIFACT[候选交付物]
    ARTIFACT --> DOMAIN
    DOMAIN --> HUMAN[业务侧比较、采纳、提交与人工确认]
```

需求分析的人工审批仍由现有RequirementService管理。Agent协作中的“结果审核/质量检查”属于自动执行步骤，不是人工审批，也不能将requirement_node直接改为approved。

## 3. 推荐嵌入代码结构

```text
backend/
├── app/
│   ├── agent_platform/                      # 所有Agent共用的基础层
│   │   ├── contracts/
│   │   │   ├── definitions.py               # AgentDefinition / WorkflowDefinition
│   │   │   ├── context.py                   # ExecutionContext、范围与预算
│   │   │   ├── requests.py                  # RunRequest / RunResult
│   │   │   ├── artifacts.py                 # 结构化交付物与来源引用
│   │   │   └── ports.py                     # 仓储、快照读取等抽象接口
│   │   ├── registry/
│   │   │   ├── agents.py                    # 按key+version查找Agent
│   │   │   ├── workflows.py                 # 按key+version查找协作流程
│   │   │   └── bootstrap.py                 # 显式注册与启动校验
│   │   ├── models/
│   │   │   ├── factory.py                   # 由model_profile构建模型客户端
│   │   │   ├── profiles.py                  # 模型名称、参数与能力要求
│   │   │   └── providers/                   # Provider适配，不放业务提示词
│   │   ├── tools/
│   │   │   ├── catalog.py                   # 工具注册、输入输出结构、版本
│   │   │   ├── policies.py                  # 权限、上下文范围与调用预算
│   │   │   └── bindings.py                  # 绑定业务端口到LangChain工具
│   │   ├── runtime/
│   │   │   ├── gateway.py                   # 创建、查询、取消执行的统一入口
│   │   │   ├── agent_runner.py              # 运行LangChain单Agent
│   │   │   ├── workflow_runner.py           # 运行LangGraph协作图
│   │   │   ├── execution.py                 # 两类Runner共用的执行生命周期
│   │   │   ├── budgets.py                   # 根任务预算分配与原子扣减
│   │   │   ├── cancellation.py              # 根任务取消与下游传播
│   │   │   └── checkpoints.py               # 图状态持久化适配
│   │   ├── persistence/
│   │   │   ├── models.py                    # 通用run/step/event/artifact表
│   │   │   ├── run_repository.py            # 租约、幂等、状态及CAS更新
│   │   │   └── artifact_repository.py       # 交付物、来源与版本存储
│   │   ├── observability/
│   │   │   ├── events.py                    # 统一执行事件
│   │   │   └── traces.py                    # 日志、耗时、usage与可选LangSmith
│   │   └── errors.py                        # 稳定错误码
│   │
│   ├── agents/                              # 独立业务Agent实现
│   │   ├── requirement/
│   │   │   ├── definition.py                # key、版本、能力、工具、模型profile
│   │   │   ├── factory.py                   # 构建create_agent
│   │   │   ├── schemas.py                   # 产品/技术/验收三类输入输出
│   │   │   ├── validators.py                # 文档章节、引用与覆盖关系校验
│   │   │   └── prompts/
│   │   │       ├── common.md
│   │   │       ├── product_design.md
│   │   │       ├── technical_solution.md
│   │   │       └── acceptance_criteria.md
│   │   ├── model_analysis/                  # 后续：模型结构与现有SQL分析
│   │   │   ├── definition.py
│   │   │   ├── factory.py
│   │   │   ├── schemas.py
│   │   │   └── prompts/
│   │   └── glossary_analysis/               # 后续：业务口径一致性分析
│   │       ├── definition.py
│   │       ├── factory.py
│   │       ├── schemas.py
│   │       └── prompts/
│   │
│   ├── agent_workflows/                     # 多Agent协作编排
│   │   └── requirement_solution/
│   │       ├── definition.py                # 工作流key、版本、子Agent版本
│   │       ├── graph.py                     # 扇出、汇总、条件分支与终止
│   │       ├── state.py                     # 类型化图状态
│   │       └── reducers.py                  # 并行结果合并规则
│   │
│   ├── integrations/agents/                 # 现有业务与Agent平台之间的桥接
│   │   ├── requirement_adapter.py           # 文档快照、候选结果与采纳
│   │   ├── requirement_context.py           # 需求专用工具的数据端口实现
│   │   └── knowledge_context.py             # 模型、SQL、规范、口径、指标读取
│   ├── services/
│   │   ├── requirement_service.py           # 现有业务状态、文档与人工确认
│   │   └── requirement_agent_service.py     # 委托Adapter/Gateway生成并采纳
│   ├── models/requirement_agent_run.py       # 需求节点与通用执行的显式绑定
│   ├── routers/requirement.py               # 面向业务的生成/查询/采纳接口
│   ├── workers/agent_worker.py              # 所有Agent共用的Worker入口
│   └── core/config.py                      # 平台与模型配置
├── tests/agent_platform/                    # 通用契约、任务、预算与恢复测试
├── tests/agents/requirement/                # 需求Agent输出与工具测试
├── tests/agent_workflows/                   # 协作结果与失败分支测试
└── run_agent_worker.py                      # 可选独立进程，同一代码库
```

目录展示目标边界；首版先实现被需求分析实际用到的模块。未来Agent与工作流目录可逐个加入，抽象端口也只按真实依赖提取，避免一次堆出大量空壳。

平台的ORM类继承现有Base，并由`app/models/__init__.py`统一显式注册；保留现有数据库初始化与迁移入口。

### 3.1 相对上一版结构的调整

| 上一版 | 新位置/方案 | 原因 |
| --- | --- | --- |
| agents/requirement/provider.py | agent_platform/models/ | Provider和模型配置供所有Agent复用 |
| agents/requirement/context.py | 通用ExecutionContext + 需求专用输入schema | 平台上下文不强制包含requirement_id/node_code |
| agents/requirement/tools.py | 平台工具目录 + integrations中的数据端口 | 工具能力可复用，范围与数据读取仍受业务校验 |
| requirement_generation_task | 通用agent_run + requirement_agent_run绑定 | 避免每加一个Agent重复建任务表 |
| requirement_generation_worker.py | workers/agent_worker.py | 统一领取、超时、重试、预算与取消 |
| RequirementService直接构建Agent | RequirementAgentService调用Gateway | 业务不依赖具体LLM或Agent实现 |
| 需求Agent内部调用其他Agent | agent_workflows统一编排 | Agent职责独立，协作拓扑可测试、可版本化 |

## 4. 模块依赖规则

1. Agent平台不导入RequirementService、WarehouseModel等业务实体；通过contracts/ports访问快照或资源。
2. `agents/requirement`可依赖平台契约、LangChain及自身结构，不直接导入模型分析Agent。
3. `agent_workflows`通过注册中心调用Agent，依赖其公开输入输出契约，不依赖内部提示词或工具实现。
4. `integrations/agents`负责连接平台端口与现有业务服务，校验真实公司、项目和资源范围。
5. `routers`只调用业务服务；模型API密钥、Agent实例、协作图不暴露给前端。
6. 所有自动执行结果先形成artifact；写入业务草稿、提交版本和人工审批由业务服务明确处理。

当工具确实由某个Agent专用时，可以保留该Agent目录下的工具定义；共享的是工具注册、权限与运行机制，不要求把所有业务代码搬入平台。

## 5. 注册中心与统一执行契约

### 5.1 AgentDefinition

| 字段 | 示例 | 说明 |
| --- | --- | --- |
| key | requirement | 稳定能力标识 |
| version | 1.0.0 | 输入输出或行为版本 |
| capabilities | product_design、technical_solution、acceptance_criteria | 同一Agent的能力模式 |
| factory | RequirementAgentFactory | 构造LangChain Agent |
| input_schema / output_schema | 按capability选择Pydantic结构 | 统一做入参和输出校验 |
| model_profile | document_reasoning | 引用平台模型配置，不在Agent中写死供应商 |
| tool_allowlist | read_confirmed_document等 | 明确工具白名单 |
| prompt_version | requirement-prompts-v1 | 追溯提示词版本 |

采用显式Python注册，不根据前端字符串动态import任意模块。重复key+version、缺少模型能力、引用不存在工具时在启动或发布工作流时直接报错。

### 5.2 WorkflowDefinition

工作流注册内容包含key、version、input_schema、output_schema、入口factory，以及固定的子Agent版本、最大步骤、最大修订轮数和结果汇总规则。根任务入队时固定这些配置，避免运行中发布新提示词导致半次任务使用两套行为。

### 5.3 通用执行输入

```json
{
  "target": {
    "kind": "agent",
    "key": "requirement",
    "version": "1.0.0",
    "capability": "technical_solution"
  },
  "input_snapshot": {"source_revision": 8, "documents": []},
  "instruction": "补充退款与重复订单处理方案",
  "model_profile": "document_reasoning",
  "idempotency_key": "run-42-tech-r8-01"
}
```

上例仅展示执行封装，实际technical_solution的documents必须由Adapter填入已确认产品文档。该结构由服务端Adapter创建。前端业务接口不直接任意指定Agent版本、model_profile、company_id或可用工具。运行范围由实际业务对象解析，不能信任模型或前端声明的归属。

后续切换多Agent时，业务Adapter仅将target改为`{kind: "workflow", key: "requirement_solution", version: "1.0.0"}`，前端仍使用需求节点的生成接口。

统一输出为RunResult：status、artifact引用、warnings、clarification_questions、usage、error。具体产品/技术/验收章节仍保留在业务artifact的强类型payload中，通用返回值不写死sections。

## 6. 多Agent协作方式

### 6.1 推荐先实现确定性工作流

技术方案设计可扩展为：

```mermaid
flowchart TD
    A[需求Adapter冻结产品文档与选定资源] --> B[检查输入与本次范围]
    B --> C[模型分析Agent：模型及SQL现状]
    B --> D[口径分析Agent：指标及业务口径]
    C --> E[按类型合并分析结果与冲突]
    D --> E
    E --> F[需求分析Agent：编写技术方案]
    F --> G[结构与覆盖关系检查]
    G -->|合格| H[候选技术方案artifact]
    G -->|可修订且未超预算| F
    G -->|关键冲突或超预算| I[需澄清/失败结果]
```

模型分析和口径分析可并行；需求分析Agent负责汇总成符合现有技术文档模板的内容。空资源分支返回“无可用资料及影响”，不能把缺少资料伪装成已验证。

这里的Agent是应用运行时的业务组件。只在未来明确接入模型/口径Agent后启用该工作流；当前第一期可只注册需求Agent并直接运行。

### 6.2 协作数据传递

子Agent返回结构化的facts、proposals、source_refs、assumptions、questions和conflicts，由汇总步骤合并。并行结果按step_key分别保存，不让两个Agent并发覆盖同一段文档。

事实需要来源，建议需要说明依据。相同资源和字段出现不同口径时记录冲突及出处，汇总Agent不能静默选择一个作为事实。工作流结束后，只把最终候选输出交给业务层，子Agent的分析产物仍可回看。

### 6.3 后续可支持Supervisor

未来需求确实需要动态拆解时，可新增受控Supervisor工作流。Supervisor只能在注册能力白名单内选择参与Agent，必须受最大委派深度、步骤数、循环轮数和根任务预算限制。

第一期不提供任意Agent互相自由调用；Agent-as-tool如后续加入，也必须通过平台Dispatcher登记父子步骤、范围和预算，不能绕过统一运行时。

## 7. 通用任务与交付物持久化

| 表 | 职责 | 关键字段/约束 |
| --- | --- | --- |
| agent_run | 一次独立Agent执行或一次完整协作工作流 | target_kind/key/version、capability、scope、config_snapshot、input_snapshot、status、幂等键、租约、预算、usage、请求人、时间 |
| agent_run_step | 根run内的Agent/汇总/校验步骤 | run_id、step_key、parent_step_id、agent_key/version、attempt、status、输入/输出artifact引用；唯一(run_id, execution_key, attempt) |
| agent_run_event | 生命周期及调用摘要 | run_id、step_id、event_type、payload、时间；不记录隐藏推理过程 |
| agent_artifact | 结构化分析、候选文档和问题清单 | run_id、step_id、artifact_type、schema_version、payload、source_refs、时间；已发布artifact不可原地修改 |
| requirement_agent_run | 需求业务与通用run的绑定 | run_id唯一、requirement_id、node_id、captured_revision、input_version_ids、is_active、adopted_revision、adopted_at |

平台表不强制包含requirement_id；公司/项目范围使用现有基础实体或明确范围字段，业务专用版本约束在绑定表中维护。以后模型分析页可增加自己的业务绑定，不改通用任务表。

`agent_run`是调度单位，`agent_run_step`是执行明细。首版Worker只领取根run，工作流Runner负责内部步骤调度，不让Worker同时从步骤表再次消费相同工作。并行分支各用独立Session写入结果。

同一需求节点的活动任务限制由绑定层的is_active维护：使用`UNIQUE(node_id) WHERE is_active`约束；跨表run.status条件不能直接写成部分唯一索引。queued/running时保持is_active=true，根run进入终态时在同一事务释放占用。

所有新表及字段都必须同步ORM中文注释、建表SQL COMMENT和实际数据库元数据。

## 8. 运行、预算与恢复

- Gateway冻结输入和配置，创建run并提交后，Worker再调用模型。
- 通用Worker通过PostgreSQL行锁与租约领取run，在事务外执行；结果写入必须通过租约所有者/代次校验。
- 根任务分配总时间、总模型调用、总工具调用和总token预算；并行分支共享原子预算，不各自复制一份总额度。
- 取消根run传播到所有未完成步骤；已取消或旧租约执行者不能发布最终候选。
- 工具可用范围是业务允许范围、工作流策略和Agent白名单的交集；子Agent不能通过委派扩大数据范围。
- 单Agent首版可从固定输入整体重跑。协作工作流引入持久Checkpoint，按run_id与workflow_version隔离图状态。
- Checkpoint不能替代run/step/artifact业务审计；恢复时使用固定配置和已发布步骤结果，避免重复完成同一逻辑步骤。
- 模型请求可能因重试重复计费。服务端只保证结果发布和业务采纳幂等，不承诺供应商调用恰好一次。
- 效果型工具以后如需加入，单独采用业务审批和幂等提交机制，不能复用只读步骤的任意重跑策略。

## 9. 需求分析Agent如何接入

保持现有三节点与生成/查询/取消/采纳的业务接口。内部按以下路径调用：

```text
requirement router
  → RequirementAgentService
    → RequirementAgentAdapter.prepare()
      → 校验节点、版本和所选资料
      → 保存需求与资源快照
    → AgentGateway.submit(target, snapshot, context)
      → 通用agent_run与Worker
      → AgentRunner / WorkflowRunner
      → 候选artifact
    → RequirementAgentAdapter.adopt()
      → 校验captured_revision和上游文档版本
      → 原子写入现有文档草稿并标记采纳
```

RequirementAgentService不自己实现模型调用、租约或轮询Worker。需求Agent不直接修改业务节点状态。换成协作workflow后，上述API和采纳规则仍保持一致。

通用运行平台不直接对前端提供任意执行入口。查询和取消先通过业务绑定确认run归属，不能通过猜测run_id读取其他公司的分析内容。

## 10. 模型、工具及版本扩展

模型profile建议按任务能力配置，例如document_reasoning、sql_analysis、lightweight_review；多个Agent可共享profile，也可按工作流配置覆盖，但覆盖项由服务端策略校验。

工具按能力注册，例如knowledge.read_metric、warehouse.read_model_snapshot、requirement.read_confirmed_document。复用的是工具契约与访问策略，具体数据访问由业务端口提供。

Agent、Workflow、Prompt、工具契约、artifact schema均记录版本。已有任务使用入队时配置快照；新版本仅影响新任务。API密钥只由运行时配置读取，配置快照保存配置标识，不复制密钥。

暂不建设无明确需求的长期记忆平台。根任务内共享的是经过整理的结构化结果与来源，不是所有Agent的完整聊天记录；跨任务复用通过已确认文档和知识资产完成。

## 11. 新增一个Agent的标准步骤

1. 在`agents/<业务名>/`定义输入输出、提示词、允许工具和factory。
2. 注册稳定key及version，并选用已有模型profile。
3. 为输出声明artifact_type和schema_version，实现对应校验器。
4. 用假模型与工具桩验证结构、上下文隔离和失败行为。
5. 从现有业务Adapter或新增业务Adapter发起执行；需要协作时注册WorkflowDefinition。
6. 新增业务采纳规则时，仅在业务集成层处理，不修改Worker或Provider。

验收标准：新增第二个Agent时，无需复制任务表、Worker、模型配置解析、预算逻辑和通用事件处理。

## 12. 实施顺序

### 第一期：平台最小闭环 + 需求Agent

落地通用契约、显式注册中心、模型工厂、单Agent Runner、通用任务/交付物、Worker和需求Adapter。先用需求Agent跑通三节点候选生成与人工采纳。

### 第二期：两个专业Agent + 一个协作工作流

增加模型分析Agent、口径分析Agent，使用LangGraph实现并行分析→汇总→有限修订。增加步骤记录、共享预算、Checkpoint和分支故障测试。

### 第三期：按业务需要扩展协作模式

再加入Supervisor动态路由、更多业务Agent或独立Worker部署。现有业务入口和人工确认体系继续复用。

### 必须覆盖的架构测试

- 注册中心冲突、未知能力、工具或schema版本不匹配可提前发现。
- 新Agent可复用平台Runner和Worker，核心模块不需要业务特判。
- 串行、并行、分支失败、部分资料缺失与合并冲突均有明确结果。
- 并行分支累计使用量不超过根预算，取消后不能继续发布交付物。
- 重启恢复不会重复采纳；旧租约或旧版本候选不能覆盖新文档。
- 单Agent和协作工作流均不能绕过现有人工审批。

## 13. 与专项方案的关系

[需求分析Agent技术方案](需求分析Agent技术方案.md)继续描述三节点文档的输入、提示词、输出校验及业务采纳。本文件定义所有Agent共用的后端组织与协作基础；专项方案中的任务表、Worker和Provider应采用本架构，不单独重复实现。

具体LangChain/LangGraph API与Checkpoint适配包需在实施时对照所锁定SDK版本验证；本文是应用代码组织设计，不表示新增框架能力已经联调完成。
