"""REQ-000022 真实 PostgreSQL 与登录鉴权，测试数据随独立 schema 事务回滚。"""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import inspect, select, update
from sqlalchemy.orm import Session

from app.core.database import Base, engine, get_db
from app.main import create_app
from app.modules.auth.models import AuthSession, AuthUser
from app.modules.prompt.models import Prompt
from app.workflow import definition as development_workbench
from app.modules.auth.service import token_digest

ROOT = '/api/v1/setting/prompt'
BODY = {'catL1Id': 'analysis', 'catL2Id': 'product', 'content': '  测试内容  '}


class PromptTest(TestCase):
    def setUp(self):
        self.conn = engine.connect()
        self.addCleanup(self.conn.close)
        self.addCleanup(self.conn.begin().rollback)
        schema = 'test_prompt_' + uuid4().hex
        self.conn.exec_driver_sql(f'CREATE SCHEMA {schema}')
        self.conn.exec_driver_sql(f'SET LOCAL search_path TO {schema}')
        Base.metadata.create_all(self.conn, tables=[AuthUser.__table__, AuthSession.__table__, Prompt.__table__])

        def database():
            with Session(self.conn, join_transaction_mode='create_savepoint') as db:
                yield db

        app = create_app()
        app.dependency_overrides[get_db] = database
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        with Session(self.conn, join_transaction_mode='create_savepoint') as db:
            for i, user in enumerate(('alice', 'bob'), 1):
                db.add(AuthUser(id=i, username=user, role='user', status='active', password_hash='unused'))
                db.flush()
                db.add(AuthSession(token_hash=token_digest(user), user_id=i,
                                   expires_at=datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=1)))
            db.commit()
        self.client.headers['Authorization'] = 'Bearer alice'

    def create(self, **changes):
        result = self.client.post(ROOT, json=BODY | changes)
        self.assertEqual(result.status_code, 201, result.text[:200])
        self.assertEqual(result.json()['code'], 0)
        return result.json()['data']['id']

    def page(self, **params):
        result = self.client.get(ROOT + '/list', params=params)
        self.assertEqual(result.status_code, 200)
        return result.json()['data']

    def test_empty_list_and_shared_crud_preserve_id_creator_and_time(self):
        self.assertEqual(self.page(), {'total': 0, 'records': []})
        pk = self.create()
        first = self.page()['records'][0]
        self.assertEqual(first, dict(id=pk, catL1Id='analysis', catL1Name='需求分析', catL2Id='product',
                                     catL2Name='产品设计', content='测试内容', createBy='1',
                                     createTime=first['createTime'], updateTime=first['createTime']))
        self.client.headers['Authorization'] = 'Bearer bob'
        path = f'/api/v1/setting/prompt/{pk}'
        response = self.client.put(path, json=BODY | {'catL2Id': 'technical', 'content': ' 甲\n乙 '})
        self.assertEqual(response.status_code, 200, response.text)
        saved = self.page()['records'][0]
        for key in ('id', 'createBy', 'createTime'):
            self.assertEqual(first[key], saved[key])
        self.assertEqual((saved['catL2Name'], saved['content']), ('技术方案设计', '甲\n乙'))
        self.assertGreater(saved['updateTime'], first['updateTime'])
        self.assertEqual(self.client.delete(path).status_code, 200)
        self.assertIsNone(self.conn.scalar(select(Prompt.id).where(Prompt.id == pk)))
        for r in (self.client.delete(path), self.client.put(path, json=BODY)):
            self.assertEqual((r.status_code, r.json()['detail']), (404, '记录不存在或已删除'))

    def test_pagination_default_and_tie_break_by_id(self):
        ids = [self.create(content=str(i)) for i in range(21)]
        self.assertEqual(len(self.page()['records']), 20)
        self.assertEqual(self.page()['records'][0]['id'], ids[-1])
        self.conn.execute(update(Prompt).values(create_time=datetime(2025, 1, 1)))
        second = self.page(pageNo=2, pageSize=10)
        self.assertEqual(second['total'], 21)
        self.assertEqual([r['id'] for r in second['records']], list(reversed(ids[1:11])))
        self.assertEqual(self.page(pageNo=20)['records'], [])
        for params in ({'pageNo': 0}, {'pageSize': 101}):
            self.assertEqual(self.client.get(ROOT + '/list', params=params).status_code, 400)

    def test_id_order_applies_before_pagination(self):
        ids = [self.create(content=str(i)) for i in range(5)]
        self.conn.execute(update(Prompt).where(Prompt.id == ids[2]).values(create_time=datetime(2025, 1, 1)))
        for page_no, expected in enumerate((ids[:2], ids[2:4], ids[4:], []), 1):
            page = self.page(pageNo=page_no, pageSize=2, sort='id_asc')
            self.assertEqual(page['total'], len(ids))
            self.assertEqual([row['id'] for row in page['records']], expected)
        invalid = self.client.get(ROOT + '/list', params={'sort': 'unknown'})
        self.assertEqual(invalid.status_code, 400)
        self.assertIn('sort', invalid.json()['detail']['fields'])

    def test_categories_are_real_workbench_nodes_and_names_are_snapshots(self):
        path = ROOT + '/category'
        def options(**params):
            return self.client.get(path, params=params).json()['data']['options']
        self.assertEqual(options(level=1), [dict(id=i, name=n) for i, n in development_workbench.STAGES])
        self.assertEqual(options(level=2, parentId='analysis'),
                         [dict(id=i, name=n) for i, n, _ in development_workbench.ANALYSIS_STEPS])
        for parent in ('testing', 'release', 'gone'):
            self.assertEqual(options(level=2, parentId=parent), [])
        for params in ({'level': 2}, {'level': 2, 'parentId': ' '}, {'level': 3}):
            self.assertEqual(self.client.get(path, params=params).status_code, 400)
        pk = self.create()
        with patch.object(development_workbench, 'STAGES', []):
            self.assertEqual(options(level=1), [])
            self.assertEqual(options(level=2, parentId='analysis'), [])
            self.assertEqual(options(level=2, parentId='development'), [])
            self.assertEqual(self.page()['records'][0]['catL1Name'], '需求分析')
            self.assertEqual(self.client.put(f'{ROOT}/{pk}', json=BODY).status_code, 400)

    def test_development_categories_create_edit_and_parent_validation(self):
        expected = [('DEV_PREPARE', '沙箱准备'), ('CODING', '代码开发'), ('SELF_CHECK', '开发联调')]
        response = self.client.get('/api/v1/setting/prompt/category?level=2&parentId=development')
        self.assertEqual(response.json()['data']['options'], [dict(id=k, name=v) for k, v in expected])
        ids = [self.create(catL1Id='development', catL2Id=key) for key, _ in expected]
        rows = self.page(sort='id_asc')['records']
        self.assertEqual([(row['catL2Id'], row['catL2Name']) for row in rows], expected)
        self.assertTrue(all(row['catL1Name'] == '代码开发' for row in rows))
        path = f'{ROOT}/{ids[0]}'
        body = BODY | {'catL1Id': 'development', 'catL2Id': 'SELF_CHECK'}
        self.assertEqual(self.client.put(path, json=body).status_code, 200)
        for invalid in (body | {'catL1Id': 'analysis'}, body | {'catL2Id': 'product'}):
            result = self.client.put(path, json=invalid)
            self.assertEqual(result.status_code, 400)
            self.assertIn('catL2Id', result.json()['detail']['fields'])
        self.assertEqual(self.page(sort='id_asc')['records'][0]['catL2Name'], '开发联调')

    def test_validation_and_length_after_trimming(self):
        missing = self.client.post(ROOT, json={})
        self.assertEqual(missing.json()['detail']['fields'],
                         dict(catL1Id='请选择一级分类', catL2Id='请选择二级分类', content='请填写提示词内容'))
        for changes, field in [({'catL1Id': 'other'}, 'catL1Id'), ({'catL2Id': 'missing'}, 'catL2Id'),
                               ({'catL1Id': 'testing'}, 'catL2Id'), ({'createBy': '2'}, 'body'),
                               ({'catL2Name': '伪造名称'}, 'body'), ({'id': 9}, 'body'),
                               ({'content': '\x00'}, 'content')]:
            res = self.client.post(ROOT, json=BODY | changes)
            self.assertEqual(res.status_code, 400)
            self.assertIn(field, res.json()['detail']['fields'])
        self.assertEqual(self.page()['total'], 0)
        full = '字' * 4999 + '🌳'
        pk = self.create(content=' \n' + full + '\t')
        for value, message in [('', '请填写提示词内容'), (' \n　', '提示词内容不能为空'),
                               (full + 'x', '提示词内容超过 5000 字符')]:
            for method, url in [('POST', ROOT), ('PUT', f'{ROOT}/{pk}')]:
                res = self.client.request(method, url, json=BODY | {'content': value})
                self.assertEqual(res.status_code, 400)
                self.assertEqual(res.json()['detail']['fields']['content'], message)
                self.assertNotIn('字字', res.text)
        self.assertEqual(self.page()['records'][0]['content'], full)
        self.assertEqual(self.page()['total'], 1)

    def test_storage_failure_rolls_back_and_hides_details(self):
        pk = self.create()
        self.conn.exec_driver_sql("""CREATE FUNCTION reject_prompt() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN RAISE EXCEPTION 'internal prompt error'; END $$""")
        self.conn.exec_driver_sql("""CREATE TRIGGER reject_prompt_change BEFORE INSERT OR UPDATE OR DELETE ON t_agent_prompt
                                   FOR EACH ROW EXECUTE FUNCTION reject_prompt()""")
        for method, url in [('POST', ROOT), ('PUT', f'{ROOT}/{pk}'), ('DELETE', f'{ROOT}/{pk}')]:
            res = self.client.request(method, url, json=BODY | {'content': '新内容'})
            self.assertEqual(res.status_code, 500)
            self.assertEqual(res.json()['detail'], '删除失败，请重试' if method == 'DELETE' else '保存失败，请重试')
        self.assertEqual(self.page()['total'], 1)
        self.assertEqual(self.page()['records'][0]['content'], '测试内容')

    def test_auth_required(self):
        self.client.headers.pop('Authorization')
        for method, suffix in [('GET', '/list'), ('GET', '/category?level=1'), ('POST', ''),
                               ('PUT', '/1'), ('DELETE', '/1')]:
            self.assertEqual(self.client.request(method, ROOT + suffix, json=BODY).status_code, 401)

    def test_incremental_sql_repeatable_and_aligned_with_initial_schema(self):
        sql_dir = Path(__file__).resolve().parents[2] / 'sql' / 'postgresql'
        sql = (sql_dir / 'schema/create_prompt.sql').read_text()
        self.assertIn(sql.strip(), (sql_dir / 'init/schema.sql').read_text())
        Prompt.__table__.drop(self.conn)
        self.conn.exec_driver_sql(sql)
        response = self.client.post(ROOT, json=BODY)
        self.assertEqual(response.status_code, 201)
        self.conn.exec_driver_sql(sql)
        self.assertEqual(self.page()['total'], 1)
        self.assertEqual([idx['name'] for idx in inspect(self.conn).get_indexes('t_agent_prompt')], ['ix_agent_prompt_create_time'])
