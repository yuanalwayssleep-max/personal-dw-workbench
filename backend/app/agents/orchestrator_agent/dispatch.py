"""主 Agent 的统一入口。受控任务不进入问答图，模型不能选择写操作。"""
from dataclasses import dataclass

from langchain_core.language_models import BaseChatModel
from langgraph.checkpoint.base import BaseCheckpointSaver

from ...agent_engine import AgentNode
from ...agent_engine.contracts import Architecture
from ...agent_engine.checkpoints import MessageJournal
from ...agent_engine.context import _dispatching, require_dispatch, supervised_child, trace_metadata
from ...agent_engine.telemetry.stage import model_stage
from ...agent_engine.engine import GuardedGraph, checkpoint_config
from ..chat_agent.attachments import AttachmentContext, answer_attachments as _attachments
from ..code_development_agent.agent import ChatCodeModel, CodeModel, develop as _develop
from ..code_development_agent.tools import SandboxTool
from ..release_agent.agent import execute as _release
from ..release_agent.contracts import ReleaseRuntime, ReleaseTask
from ..requirement_analysis_agent.agent import InvalidDocument, generate_requirement_document
from ..requirement_analysis_agent.nodes import analysis_report
from ...agent_engine.telemetry.logging import get_logger
from ...agent_engine.sandbox import SandboxError
from .controlled import CodeRuntime, CodingTask, DesignTask, DocumentRejected, EditReview, document_plan, review_document
from .design_supervisor import DesignSupervisor, SupervisionError
from .registry import CHAT_AGENT, CHAT_ROLES, CODING_AGENT, DESIGN_AGENT, RELEASE_AGENT
from .state import ChatState

logger = get_logger("uvicorn.error.workbench")


def _review_log(child: dict[str, str], entry: str, node: str, decision: str) -> None:
    logger.info("agent_review trace_id=%s child_run_id=%s entry=%s node=%s decision=%s",
                child["trace_id"], child["agent_run_id"], entry, node, decision)


@dataclass(frozen=True, slots=True)
class Conversation:
    state: ChatState
    thread_id: str | None = None
    context: AttachmentContext | None = None


@dataclass(frozen=True, slots=True)
class Orchestrator:
    """每个应用共用一份能力配置。计划、审核和执行上下文仅在本轮有效。"""
    questions: GuardedGraph | None = None
    documents: GuardedGraph | None = None
    checkpointer: BaseCheckpointSaver | None = None
    model: BaseChatModel | None = None
    architecture: Architecture | None = None

    async def run(self, task: Conversation | DesignTask | CodingTask | ReleaseTask, *,
                  runtime: CodeRuntime | ReleaseRuntime | None = None):
        action = {Conversation: "conversation", DesignTask: "design", CodingTask: "coding",
                  ReleaseTask: "release"}.get(type(task))
        if action is None:
            raise ValueError("未注册的 Agent 任务")
        with _dispatching(action, None if isinstance(task, ReleaseTask) else task.thread_id):
            if isinstance(task, ReleaseTask):
                if not isinstance(runtime, ReleaseRuntime):
                    raise ValueError("回归与发布需要已授权的执行环境")
                if task.entry not in ("workbench", "agent_task") or task.action not in ("regression", "deploy"):
                    raise ValueError("未知的回归与发布任务")
                if task.action == "deploy" and (task.entry != "workbench" or task.confirmed is not True):
                    raise SandboxError("部署只允许由工作台明确确认后执行")
                with supervised_child(RELEASE_AGENT, action=f"release:{task.action}"):
                    return await _release(task, runtime)
            if isinstance(task, CodingTask):
                if task.entry not in ("workbench", "agent_task") or not isinstance(runtime, CodeRuntime):
                    raise ValueError("代码开发需要已授权的执行环境")
                if not task.instruction.strip():
                    raise ValueError("代码开发输入不能为空")
                return await self._code(task, runtime)
            if runtime is not None:
                raise ValueError("当前任务不能使用代码执行环境")
            if isinstance(task, DesignTask):
                return await self._design(task)
            return await self._conversation(task)

    async def _conversation(self, task: Conversation) -> ChatState:
        if self.questions is None:
            raise RuntimeError("问答能力尚未就绪")
        config = {"configurable": checkpoint_config(), "metadata": trace_metadata()}
        persistent = "thread_id" in config["configurable"]
        if persistent:
            config["metadata"]["retention"] = "qa-v1"
        return await self.questions.ainvoke(task.state, config=config, durability="async" if persistent else None,
                                            context=task.context)

    async def _design(self, task: DesignTask) -> dict:
        code = document_plan(task)
        if self.documents is None:
            raise RuntimeError("文档生成能力尚未就绪")
        if self.model is None:
            raise SupervisionError("主 Agent 复核模型尚未就绪")
        if not task.instruction.strip():
            raise ValueError("需求分析输入不能为空")
        supervisor = DesignSupervisor(self.model, self.checkpointer, task, code)
        prompt = task.instruction
        for attempt in range(2):
            try:
                with supervised_child(DESIGN_AGENT, action="design"), model_stage(code, code):
                    child = trace_metadata()
                    sections = await generate_requirement_document(
                        self.documents, prompt, node_code=code)
                review_document(code, sections)
                report = analysis_report(task.node, sections) if task.entry == "workbench" else None
                if report and len(report["document_markdown"]) > 200000:
                    raise DocumentRejected("请将设计文档精简到 20 万字符以内")
            except (InvalidDocument, DocumentRejected) as exc:
                _review_log(child, task.entry, task.node, "reject" if attempt else "revise")
                if attempt:
                    raise DocumentRejected(str(exc)) from None
                # 仅纠正已返回的不合格文档。复用原输入和线程，不回填上一轮的模型输出。
                prompt = f"主 Agent 复核意见：{exc}。仅重做 {code}，返回完整文档。\n{task.instruction}"
                continue
            # 已有明确待补充问题时交回用户，不能让模型改写以消除阻塞。
            if report and report["questions"]:
                _review_log(child, task.entry, task.node, "blocked")
                return report
            with model_stage("orchestrator_review", code):
                verdict = await supervisor.review(sections)
            if verdict.decision == "revise":
                _review_log(child, task.entry, task.node, "reject" if attempt else "revise")
                if attempt:
                    raise DocumentRejected("文档经一次修订仍未通过主 Agent 内容复核")
                prompt = f"主 Agent 修改建议（仅限当前文档）：{verdict.feedback}\n{task.instruction}"
                continue
            _review_log(child, task.entry, task.node, "accept")
            return report if report is not None else sections

    async def _code(self, task: CodingTask, runtime: CodeRuntime) -> tuple[str, bool]:
        journal = MessageJournal.for_entry(self.checkpointer, task.thread_id) if task.thread_id else None
        review = EditReview(runtime)
        # 文件操作有副作用。复核失败或执行中断都不得自动重放。
        with supervised_child(CODING_AGENT, action="coding"), model_stage("code_development"):
            child = trace_metadata()
            model = (ChatCodeModel(runtime.model, runtime.max_steps) if runtime.model is not None
                     else CodeModel(runtime.config))
            tool = SandboxTool(runtime.box, unit=runtime.unit, snapshot=runtime.snapshot)
            result = await _develop(tool, model, task.instruction,
                                    runtime.clean, review.record, journal=journal)
        try:
            accepted = review.accept(*result)
        except SandboxError:
            _review_log(child, task.entry, "coding", "reject")
            raise
        _review_log(child, task.entry, "coding", "accept")
        return accepted


async def conversation(agent: Orchestrator, state: ChatState, thread_id: str | None = None, *,
                       context: AttachmentContext | None = None) -> ChatState:
    return await agent.run(Conversation(state, thread_id, context))


async def answer_attachments(model: BaseChatModel, state: ChatState, context: AttachmentContext) -> str:
    with supervised_child(CHAT_AGENT, action="conversation:attachment"), model_stage("attachment_answer"):
        return await _attachments(model, state, context)


async def delegate(node: AgentNode, inputs: ChatState) -> str:
    async def reply() -> str:
        answer = await node.reply(inputs)
        if not isinstance(answer, str) or not answer.strip() or "\x00" in answer:
            raise ValueError("Agent 未返回有效文本")
        return answer

    # 显式命令仅提交、查询或取消任务。实际代码循环继承提交时的根编号，避免重复计数。
    require_dispatch("conversation")
    if node.name == "code_agent":
        return await reply()
    with supervised_child(CHAT_ROLES.get(node.name, node.name), action=f"conversation:{node.name}"):
        stage = {"general": "chat_answer", "code_advice": "code_advice"}.get(node.name)
        with model_stage(stage):
            return await reply()
