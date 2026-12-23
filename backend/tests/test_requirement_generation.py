"""智能问答、工作台和检查点测试共用的本地文档模型。"""
import json
from uuid import uuid4

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

from app.agents.requirement_analysis_agent.output import OUTPUT_MODELS
from app.agents.requirement_analysis_agent.templates import TEMPLATE_MAP


class DocumentModel(BaseChatModel):
    calls: int = 0
    failure: bool = False
    seen: list[str] = Field(default_factory=list)

    @property
    def _llm_type(self):
        return 'local-structured-document-test'

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.calls += 1
        if self.failure:
            raise RuntimeError('模拟模型不可用')
        content = next(m.content for m in reversed(messages) if isinstance(m, HumanMessage))
        self.seen.append(content)
        data = json.loads(content[content.index('{'):])
        code = data['node_code']
        sections = {part['key']: f"{part['title']}：PR-001、TD-001、AC-001的确定性测试正文及判定条件。"
            for part in TEMPLATE_MAP[code]['sections']}
        message = AIMessage(content='', tool_calls=[{
            'name': OUTPUT_MODELS[code].__name__,
            'args': {'node_code': code, 'sections': sections}, 'id': 'call-'+uuid4().hex, 'type': 'tool_call',
        }])
        return ChatResult(generations=[ChatGeneration(message=message)])
