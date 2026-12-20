"""页面生成接口、严格章节与真实Checkpoint存储联调；模型使用本地工具调用桩。"""
import asyncio
import json
from pathlib import Path
from datetime import datetime
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch
from fastapi import HTTPException
from app.services.requirement_service import RequirementService
from uuid import uuid4

from httpx import ASGITransport, AsyncClient
from langchain.agents import create_agent
from langchain.agents.structured_output import ToolStrategy
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg import AsyncConnection, sql
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row
from pydantic import Field, ValidationError
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.agents.require_agent.agent import SYSTEM_PROMPT
from app.agents.require_agent.output import DocumentOutput, OUTPUT_MODELS, CHECKPOINT_TYPES
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from app.core.config import settings
from app.core.database import Base, get_db
from app.main import create_app
from app.models.company import Company
from app.models.project import WorkspaceProject
from app.models.requirement import RequirementEvent
from app.services.requirement_templates import CODES, PROPOSAL_CODE, TEMPLATE_MAP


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


class RequirementGenerationTest(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.uri = settings.psycopg_database_url.get_secret_value()
        self.schema = 'test_generation_' + uuid4().hex
        async with await AsyncConnection.connect(self.uri, autocommit=True) as conn:
            await conn.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(self.schema)))
        self.engine = create_engine(settings.database_url, connect_args={'options':f'-csearch_path={self.schema}'})
        Base.metadata.create_all(self.engine)
        self.sessions = sessionmaker(self.engine, expire_on_commit=False)
        with self.sessions() as db:
            company=Company(company_name='生成测试公司');db.add(company);db.flush()
            db.add(WorkspaceProject(id='p',project_name='生成测试项目',company_id=company.id));db.commit()
        self.connection = await AsyncConnection.connect(
            make_conninfo(self.uri,options=f'-csearch_path={self.schema}'),autocommit=True,
            prepare_threshold=0,row_factory=dict_row)
        self.saver = AsyncPostgresSaver(self.connection,serde=JsonPlusSerializer(allowed_msgpack_modules=CHECKPOINT_TYPES))
        await self.saver.setup()
        self.model = DocumentModel()
        self.agent = create_agent(model=self.model,tools=[],system_prompt=SYSTEM_PROMPT,
            response_format=ToolStrategy(schema=DocumentOutput),checkpointer=self.saver)
        self.app=create_app()
        from app.routers.auth import require_user
        # 本模块隔离生成工作流；真实令牌鉴权由 test_auth 覆盖。
        self.app.dependency_overrides[require_user] = lambda: None
        self.app.state.requirement_agent=self.agent
        self.app.state.checkpointer=self.saver
        def database():
            with self.sessions() as db:yield db
        self.app.dependency_overrides[get_db]=database
        self.client=AsyncClient(transport=ASGITransport(app=self.app),base_url='http://test')

    async def asyncTearDown(self):
        await self.client.aclose()
        await self.connection.close()
        self.engine.dispose()
        async with await AsyncConnection.connect(self.uri,autocommit=True) as conn:
            await conn.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(self.schema)))

    def creation_payload(self, category='business', idea=''):
        return {'title': '订单渠道统计', 'idea': idea,
            'company_name': '生成测试公司', 'project_id': 'p',
            'category': category, 'idempotency_key': uuid4().hex}

    async def create(self, category='business', idea=''):
        response = await self.client.post('/api/v1/requirements', json=self.creation_payload(category, idea))
        self.assertEqual(response.status_code, 200, response.text)
        self.result = response.json()['data']

    async def refresh(self):
        response = await self.client.get(f"/api/v1/requirements/{self.result['id']}")
        self.assertEqual(response.status_code, 200, response.text)
        self.result = response.json()['data']

    def command(self):
        return dict(expected_revision=self.result['revision'], operator='测试编辑人', idempotency_key=uuid4().hex)

    def payload(self, code, sections=None):
        node = next(n for n in self.result['nodes'] if n['node_code'] == code)
        return {**self.command(), 'sections': node['draft_sections'] if sections is None else sections,
            'output_version_id': node['current_output_version_id']}

    async def update(self, code, sections=None):
        payload = self.payload(code, sections)
        response = await self.client.post(
            f"/api/v1/requirements/{self.result['id']}/nodes/{code}/update", json=payload)
        self.assertEqual(response.status_code, 200, response.text)
        await self.refresh()
        return payload

    async def test_create_with_prompt_runs_once_on_concurrent_retries(self):
        payload = self.creation_payload(idea='按渠道展示支付金额。')
        url = '/api/v1/requirements'
        responses = await asyncio.gather(*(self.client.post(url, json=payload) for _ in range(2)))
        for response in responses:
            self.assertEqual(response.status_code, 200, response.text)
        results = [response.json()['data'] for response in responses]
        self.assertEqual(results[0]['id'], results[1]['id'])
        self.assertEqual(results[0]['pipeline']['id'], results[1]['pipeline']['id'])
        first = min(results, key=lambda result: result['revision'])
        self.assertEqual(first['current_node'], 'product_design')
        self.assertEqual(first['pipeline']['status'], 'running')
        self.assertEqual([n['status'] for n in first['nodes']], ['completed', 'queued', 'queued', 'queued'])
        self.assertEqual(first['nodes'][0]['current_version']['sections'], {'prompt': payload['idea']})
        retry = await self.client.post(url, json=payload)
        self.assertEqual(retry.status_code, 200, retry.text)
        self.assertEqual(retry.json()['data']['status'], 'idle')
        conflict = await self.client.post(url, json={**payload, 'idea': '其他内容'})
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(self.model.calls, 3)
        contexts = [json.loads(text[text.index('{'):]) for text in self.model.seen]
        self.assertEqual([c['node_code'] for c in contexts], list(CODES))
        self.assertIn(payload['idea'], contexts[0]['completed_inputs']['documents'][0]['content'])

    async def test_invalid_creation_prompt_rolls_back(self):
        payload = self.creation_payload(idea='todo')
        response = await self.client.post('/api/v1/requirements', json=payload)
        self.assertEqual(response.status_code, 400, response.text)
        with self.sessions() as db:
            self.assertIsNone(db.scalar(select(RequirementEvent)))
        response = await self.client.post('/api/v1/requirements', json={**payload, 'idea': ''})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIsNone(response.json()['data']['pipeline'])
        self.assertEqual(self.model.calls, 0)

    async def test_blank_creation_prompt_does_not_require_agent(self):
        self.app.state.requirement_agent = None
        for idea in ('', '  \n\t'):
            await self.create(idea=idea)
            self.assertEqual(self.result['current_node'], PROPOSAL_CODE)
            self.assertIsNone(self.result['pipeline'])
            self.assertEqual([n['status'] for n in self.result['nodes']], ['idle'] * 4)
        response = await self.client.post('/api/v1/requirements', json=self.creation_payload(idea='按渠道统计'))
        self.assertEqual(response.status_code, 503)
        self.assertEqual(self.model.calls, 0)

    async def test_automatic_execution_and_idempotency(self):
        await self.create()
        self.assertEqual([n['status'] for n in self.result['nodes']], ['idle'] * 4)
        self.assertEqual(self.model.calls, 0)
        payload = await self.update(PROPOSAL_CODE, {'prompt': '按渠道展示支付金额。'})
        self.assertEqual(self.model.calls, 3)
        self.assertEqual(self.result['status'], 'idle')
        self.assertEqual([n['status'] for n in self.result['nodes']], ['completed'] * 4)
        self.assertTrue(all('reviews' not in n and 'approved_output_version_id' not in n for n in self.result['nodes']))
        revision = self.result['revision']
        response = await self.client.post(
            f"/api/v1/requirements/{self.result['id']}/nodes/{PROPOSAL_CODE}/update", json=payload)
        self.assertEqual(response.status_code, 200, response.text)
        await self.refresh()
        self.assertEqual(self.result['revision'], revision)
        self.assertEqual(self.model.calls, 3)
        from app.models.requirement import RequirementReview
        from sqlalchemy import func
        with self.sessions() as db:
            self.assertEqual(db.scalar(select(func.count()).select_from(RequirementReview)), 0)
        for index, text in enumerate(self.model.seen):
            context = json.loads(text[text.index('{'):])
            self.assertEqual(len(context['completed_inputs']['documents']), index + 1)
        self.assertTrue([item async for item in self.saver.alist(None)])

    async def test_manual_text_preserved_only_descendants_run(self):
        await self.create(idea='按渠道展示支付金额。')
        await self.refresh()
        old = self.result['nodes'][1]['current_version']
        proposal = self.result['nodes'][0]['current_output_version_id']
        sections = {part['key']: '人工编辑：' + part['title'] for part in TEMPLATE_MAP[CODES[0]]['sections']}
        await self.update(CODES[0], sections)
        self.assertEqual(self.model.calls, 5)
        self.assertEqual(self.result['nodes'][1]['draft_sections'], sections)
        self.assertEqual(self.result['nodes'][0]['current_output_version_id'], proposal)
        response = await self.client.get(f"/api/v1/requirements/{self.result['id']}/versions/{old['id']}")
        self.assertEqual(response.json()['data']['content'], old['content'])
        self.assertEqual(self.result['nodes'][2]['input_snapshot']['documents'][1]['id'],
            self.result['nodes'][1]['current_output_version_id'])
        await self.update(CODES[1])
        self.assertEqual(self.model.calls, 6)
        await self.update(CODES[2])
        self.assertEqual(self.model.calls, 6)
        self.assertEqual(self.result['status'], 'idle')
        base = f"/api/v1/requirements/{self.result['id']}"
        response = await self.client.post(base + '/archive', json=self.command())
        self.assertEqual(response.status_code, 200, response.text)
        self.result = response.json()['data']
        self.assertEqual(self.result['status'], 'completed')
        await self.update(CODES[2])
        self.assertEqual(self.result['status'], 'idle')
        self.assertEqual(self.model.calls, 6)

    async def test_failure_stops_preserves_history_and_retry(self):
        await self.create(idea='按渠道展示支付金额。')
        await self.refresh()
        old = self.result['nodes'][1]['current_output_version_id']
        self.model.failure = True
        await self.update(PROPOSAL_CODE, {'prompt': '新增退款统计'})
        self.assertEqual(self.result['status'], 'failed')
        self.assertEqual([n['status'] for n in self.result['nodes']], ['completed', 'failed', 'idle', 'idle'])
        self.assertEqual(self.result['nodes'][1]['current_output_version_id'], old)
        self.model.failure = False
        await self.update(PROPOSAL_CODE)
        self.assertEqual(self.result['status'], 'idle')

    async def test_advice_updates_only_current_node_with_local_full_text(self):
        for code in [PROPOSAL_CODE, *CODES]:
            with self.subTest(code=code):
                await self.create(idea='按渠道展示支付金额。')
                await self.refresh()
                old = {n['node_code']: n['current_output_version_id'] for n in self.result['nodes']}
                sections = {p['key']: '尚未保存的人工编辑：' + p['title'] for p in TEMPLATE_MAP[code]['sections']}
                body = {**self.payload(code, sections), 'instruction': '精简为最小MVP，保留主要功能'}
                calls = self.model.calls
                base = f"/api/v1/requirements/{self.result['id']}"
                response = await self.client.post(base + f'/nodes/{code}/advice', json=body)
                self.assertEqual(response.status_code, 200, response.text)
                result = response.json()['data']
                self.assertEqual(result['generation']['status'], 'succeeded')
                self.assertEqual(self.model.calls, calls + 1)
                context = json.loads(self.model.seen[-1][self.model.seen[-1].index('{'):])
                self.assertEqual(context['current_text'], sections)
                self.assertEqual(context['revision_instruction'], body['instruction'])
                node = next(n for n in result['nodes'] if n['node_code'] == code)
                self.assertNotEqual(node['current_output_version_id'], old[code])
                self.assertEqual(result['status'], 'idle')
                for n in result['nodes']:
                    if n['node_code'] != code:
                        self.assertEqual(n['current_output_version_id'], old[n['node_code']])
                if code == PROPOSAL_CODE:
                    self.assertEqual(result['idea'], node['draft_sections']['prompt'])
                again = await self.client.post(base + f'/nodes/{code}/advice', json=body)
                self.assertEqual(again.status_code, 200, again.text)
                self.assertEqual(self.model.calls, calls + 1)
                history = await self.client.get(base + f"/versions/{old[code]}")
                self.assertEqual(history.status_code, 200)

    async def test_advice_failure_and_invalid_input_preserve_original(self):
        await self.create(idea='按渠道展示支付金额。')
        await self.refresh()
        code = CODES[0]
        old = self.result['nodes'][1]
        base = f"/api/v1/requirements/{self.result['id']}/nodes/{code}/advice"
        body = {**self.payload(code), 'instruction': '缩小范围'}
        invalid = await self.client.post(base, json={**body, 'instruction': '  '})
        self.assertEqual(invalid.status_code, 422)
        conflict = await self.client.post(base, json={**body, 'expected_revision': 1})
        self.assertEqual(conflict.status_code, 409)
        self.model.failure = True
        response = await self.client.post(base, json=body)
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()['data']
        self.assertEqual(result['generation']['status'], 'failed')
        self.assertEqual(result['nodes'][1]['current_output_version_id'], old['current_output_version_id'])
        self.assertEqual(result['nodes'][1]['draft_sections'], old['draft_sections'])

    async def test_validation_conflicts_and_removed_endpoints(self):
        await self.create()
        base = f"/api/v1/requirements/{self.result['id']}"
        for sections in ({}, {'prompt': '   '}, {'prompt': 'todo'}, {'unknown': '正文'}):
            response = await self.client.post(base + '/nodes/requirement_proposal/update',
                json=self.payload(PROPOSAL_CODE, sections))
            self.assertEqual(response.status_code, 400, response.text)
        response = await self.client.post(base + '/nodes/product_design/update',
            json=self.payload(CODES[0], {p['key']: '人工正文' for p in TEMPLATE_MAP[CODES[0]]['sections']}))
        self.assertEqual(response.status_code, 409, response.text)
        payload = self.payload(PROPOSAL_CODE)
        payload['output_version_id'] = 999999
        response = await self.client.post(base + '/nodes/requirement_proposal/update', json=payload)
        self.assertEqual(response.status_code, 409)
        for action in ('confirm', 'submit', 'withdraw', 'reviews', 'generate'):
            response = await self.client.post(base + '/nodes/product_design/' + action, json=self.command())
            self.assertEqual(response.status_code, 404)
        await self.refresh()
        self.assertEqual(self.model.calls, 0)
        self.assertEqual(self.result['revision'], 1)
        self.assertIsNone(self.result['nodes'][0]['current_output_version_id'])

    async def test_categories_rename_delete_preserve_history(self):
        for category in ('business', 'data', 'technical'):
            await self.create(category)
            self.assertEqual(self.result['category'], category)
            self.assertEqual(len(self.result['nodes']), 4)
        await self.update(PROPOSAL_CODE, {'prompt': '按渠道展示支付金额。'})
        old = self.result['nodes'][1]['current_output_version_id']
        base = f"/api/v1/requirements/{self.result['id']}"
        response = await self.client.put(base + '/title', json={**self.command(), 'title': '新标题'})
        self.assertEqual(response.status_code, 200, response.text)
        self.result = response.json()['data']
        response = await self.client.delete(base, params=self.command())
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual((await self.client.get(base)).status_code, 404)
        from app.models.requirement import RequirementOutputVersion
        with self.sessions() as db:
            self.assertIsNotNone(db.get(RequirementOutputVersion, old))
