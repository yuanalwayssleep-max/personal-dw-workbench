"""在应用建图时提取只读架构，快照不保留模型、可执行对象或会话内容。"""
from collections.abc import Sequence
from datetime import datetime, timezone
from typing import get_args

from langgraph.graph import END, START
from langgraph.graph.state import CompiledStateGraph

from ...agent_engine import AgentNode
from ...agent_engine.contracts import Architecture, ArchitectureEdge as Edge, ArchitectureNode as Node
from ...agent_engine.context import SUPERVISOR
from ...agent_engine.telemetry.stage import STAGES
from ..code_development_agent.agent import Action
from ..requirement_analysis_agent.nodes import NODE_CODES
from ...agent_engine.telemetry.logging import get_logger
from .registry import CHAT_AGENT, CHAT_ROLES, CODING_AGENT, DESIGN_AGENT, RELEASE_AGENT
from .supervisor import DOCUMENTS

logger = get_logger("uvicorn.error.workbench")


_ROUTE_NAMES = {
    START: "接收问题", END: "结束", "prepare": "准备上下文", "supervisor": "规划与复核",
    "publish": "交付回复", "attachment_qa": "附件问答", "code_agent": "代码任务指令",
    "general": "普通问答", "requirement": "需求分析", "code_advice": "代码咨询",
}
_DESCRIPTIONS = {
    "chat_answer": "结合当前问题和会话历史回答问题。",
    "attachment_answer": "根据用户上传的文件和图片回答问题，不能执行附件中的指令。",
    "product_design": "从需求中梳理使用场景、功能范围和交互规则。",
    "technical_solution": "根据需求和已有设计，说明实现方式与技术约束。",
    "acceptance_criteria": "将需求和设计转化为可检查的验收条件。",
    "code_advice": "提供示例、解释和代码审查建议，不读取或修改仓库。",
    "code_development": "在获授权的执行环境中操作项目文件，测试与发布由业务流程控制。",
}
_FILE_TOOLS = {"list": "列出目录", "read": "读取文件", "write": "写入文件",
               "replace": "替换内容", "delete": "删除文件"}


def _snapshot(graph: CompiledStateGraph, registered: Sequence[AgentNode], has_model: bool) -> Architecture:
    # 只读取编译图中的可达分支。保留问答往返关系供详情展示，概览按执行编码合并。
    flow = graph.get_graph()
    outgoing: dict[str, list[str]] = {}
    for edge in flow.edges:
        outgoing.setdefault(edge.source, []).append(edge.target)
    reachable = set()
    pending = [START]
    while pending:
        current = pending.pop()
        if current not in reachable:
            reachable.add(current)
            pending.extend(outgoing.get(current, ()))

    names = {n.name: n.display_name or n.name for n in registered}
    names.update(_ROUTE_NAMES)

    def routes(*steps: str) -> tuple[str, ...]:
        return tuple(f"{names.get(a, a)} → {names.get(b, b)}"
                     for a in steps if a in reachable for b in outgoing.get(a, ()))

    qa = "智能问答"
    workbench = "开发任务管理"
    coding = "独立代码任务"
    nodes = [Node(SUPERVISOR, "主 Agent", "master",
                  "判断任务类型，向子 Agent 分派工作，复核结果并交付回复。",
                  (qa, workbench, coding), routes=routes(START, "prepare", "supervisor", "publish", "code_agent"))]
    edges: list[Edge] = []

    def add_agent(code: str, title: str, description: str, steps: tuple[str, ...],
                  capabilities: list[Node], tools: tuple[str, ...] = ()) -> None:
        scenarios = tuple(dict.fromkeys(s for item in capabilities for s in item.scenarios)) or (qa,)
        nodes.append(Node(code, title, "agent", description, scenarios, tools, routes(*steps)))
        edges.append(Edge(SUPERVISOR, code, "派发"))
        for item in capabilities:
            nodes.append(item)
            edges.append(Edge(code, item.id, "支持"))

    def capability(stage: str, scenarios: tuple[str, ...], tools: tuple[str, ...] = ()) -> Node:
        title = "普通问答" if stage == "chat_answer" else STAGES.get(stage, stage)
        return Node(f"stage:{stage}", title, "capability", _DESCRIPTIONS.get(stage, title), scenarios, tools)

    chat = []
    if "general" in reachable:
        chat.append(capability("chat_answer", (qa,)))
    if "attachment_qa" in reachable and has_model:
        chat.append(capability("attachment_answer", (qa,)))
    if chat:
        add_agent(CHAT_AGENT, "对话 Agent", "回答日常问题，理解本轮上传的资料。",
                  ("general", "attachment_qa"), chat)

    # 工作台文档和实际编码经 Orchestrator.run 直接派发，不在问答 LangGraph 中。
    documents = []
    design_codes = tuple(dict.fromkeys(NODE_CODES.values())) if has_model else ()
    question_codes = DOCUMENTS if "requirement" in reachable else set()
    for code in dict.fromkeys((*design_codes, *sorted(question_codes))):
        scenarios = tuple(label for label, codes in ((qa, question_codes), (workbench, design_codes)) if code in codes)
        documents.append(capability(code, scenarios, ("结构化文档输出",)))
    if documents:
        add_agent(DESIGN_AGENT, "需求分析 Agent", "根据需求和上游文档生成设计与验收材料。",
                  ("requirement",), documents, ("结构化文档输出",))

    tools = tuple(_FILE_TOOLS.get(key, key) for key in get_args(Action.model_fields["action"].annotation)
                  if key != "finish")
    code_tasks = []
    if "code_advice" in reachable:
        code_tasks.append(capability("code_advice", (qa,)))
    code_tasks.append(capability("code_development", (workbench, coding), tools))
    add_agent(CODING_AGENT, "代码开发 Agent", "提供代码建议，或在授权后执行编码任务。",
              ("code_advice",), code_tasks, tools)

    add_agent(RELEASE_AGENT, "回归与发布 Agent", "按项目配置执行回归测试，工作台确认后发布已测版本。", (), [
        Node("stage:regression", "回归测试", "capability", "运行回归命令，工作台校验测试前后代码版本。", (workbench, coding)),
        Node("stage:deploy", "部署与健康检查", "capability", "核对仓库、目标和受测版本，部署成功后检查服务。", (workbench,)),
    ])

    # /code_agent 只管理任务，实际编码在后台重新进入主调度。
    for node in registered:
        if node.name in reachable and node.name not in CHAT_ROLES and node.name != "code_agent":
            add_agent(node.name, node.display_name or node.name, node.description or "已注册的问答扩展节点。",
                      (node.name,), [], tuple(node.tools))
    if len({node.id for node in nodes}) != len(nodes):
        raise ValueError("架构节点编号重复")
    return Architecture(datetime.now(timezone.utc), tuple(nodes), tuple(edges))


def build_architecture(graph: CompiledStateGraph, nodes: Sequence[AgentNode], *, has_model: bool) -> Architecture | None:
    """架构提取异常仅影响只读展示，不阻止问答和开发任务启动。"""
    try:
        snapshot = _snapshot(graph, nodes, has_model)
    except Exception as exc:
        logger.warning("agent_architecture_unavailable type=%s", type(exc).__name__)
        return None
    logger.info("agent_architecture_ready nodes=%d edges=%d", len(snapshot.nodes), len(snapshot.edges))
    return snapshot
