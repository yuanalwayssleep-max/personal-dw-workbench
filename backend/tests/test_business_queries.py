"""项目名称批量解析、服务事务边界与 SQL 快照并发回归。"""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from fastapi import HTTPException
from sqlalchemy import event, select
from sqlalchemy.exc import IntegrityError

from app.modules.company.models import Company
from app.modules.company.service import CompanyService
from app.modules.environment.models import WorkspaceEnvironment
from app.modules.knowledge.glossary_service import BusinessGlossaryService
from app.modules.knowledge.metric_service import MetricDefinitionService
from app.modules.knowledge.models import (
    BusinessGlossary, GlossaryProjectLink, KnowledgeNote, KnowledgeStandard,
    MetricDefinition, MetricProjectLink, StandardProjectLink,
)
from app.modules.knowledge.schemas import KnowledgeNoteCreate
from app.modules.knowledge.service import KnowledgeService
from app.modules.knowledge.standard_service import KnowledgeStandardService
from app.modules.project.models import WorkspaceProject
from app.modules.sql_workspace.asset_models import SqlAsset, SqlSnapshot
from app.modules.sql_workspace.asset_schemas import QueryRunCreate
from app.modules.sql_workspace.service import SqlWorkspaceService
from app.modules.warehouse.models import WarehouseModel, WarehouseModelProjectLink
from app.modules.warehouse.service import WarehouseModelService
from tests.test_environment_and_incident import WorkspaceTest


class BusinessQueryTest(WorkspaceTest):
    def setUp(self):
        super().setUp()
        with self.sessions.begin() as db:
            db.add(WorkspaceEnvironment(id=1, company_id=1, environment_code='env',
                                        environment_name='交易', dialect='SQL'))

    def read_list(self, method):
        statements = []

        def record(conn, cursor, statement, *args):
            if statement.lstrip().upper().startswith('SELECT'):
                statements.append(statement)

        with self.sessions() as db:
            conn = db.connection()
            event.listen(conn, 'before_cursor_execute', record)
            try:
                items = method(db)
            finally:
                event.remove(conn, 'before_cursor_execute', record)
        self.assertLessEqual(len(statements), 3)
        self.assertNotIn('account_password', ' '.join(statements))
        return items

    def test_batch_names_scope_order_and_empty_links(self):
        with self.sessions.begin() as db:
            db.add_all([Company(id=2, company_name='乙'), Company(id=3, company_name='空公司')])
            db.flush()
            for key, name, company in [('p', '订单', 1), ('q', '支付', 1), ('r', '订单', 2)]:
                db.add(WorkspaceProject(id=key, project_name=name, company_id=company))
            db.flush()
            for i in range(1, 21):
                company = 2 if i == 20 else 1
                ids = ['r'] if i == 20 else ['q', 'p']
                db.add_all([
                    BusinessGlossary(id=i, glossary_name=f'交易{i}', business_domain='交易', definition='支付',
                        company_id=company, project_links=[GlossaryProjectLink(project_id=k) for k in ids]),
                    KnowledgeStandard(id=i, standard_name=f'命名{i}', standard_type='表', rule_content='规则',
                        company_id=company, project_links=[StandardProjectLink(project_id=k) for k in ids]),
                    MetricDefinition(id=i, metric_name=f'金额{i}', metric_code=f'pay{i}', business_domain='交易',
                        metric_category='原子', definition='支付', calculation_rule='求和', time_granularity='日',
                        company_id=company, project_links=[MetricProjectLink(project_id=k) for k in ids]),
                    WarehouseModel(id=i, model_code=f'orders{i}', model_name='订单', model_database_name='dw',
                        model_table_name='orders', layer='dwd', subject_domain='交易', model_type='明细',
                        storage_type='表', table_description='订单', company_id=company,
                        project_links=[WarehouseModelProjectLink(project_id=k) for k in ids]),
                ])
            db.add(BusinessGlossary(id=21, glossary_name='公共', business_domain='交易', definition='通用'))

        names = {'p': '订单', 'q': '支付', 'r': '订单'}
        for method in (BusinessGlossaryService().list_glossaries, KnowledgeStandardService().list_standards,
                       MetricDefinitionService().list_metrics, WarehouseModelService().list_models):
            with self.subTest(method=method.__name__):
                rows = self.read_list(method)
                self.assertEqual(len(rows), 21 if method.__name__ == 'list_glossaries' else 20)
                for row in rows:
                    expected = [] if row.id == 21 else ['r'] if row.id == 20 else ['p', 'q']
                    self.assertCountEqual(row.project_ids, expected)
                    self.assertEqual(row.project_names, [names[k] for k in row.project_ids])
        companies = self.read_list(CompanyService().list_companies)
        self.assertEqual([(c.projectCount, c.environmentCount) for c in companies], [(2, 1), (1, 0), (0, 0)])
        self.assertCountEqual(companies[0].projectNames, ['订单', '支付'])

    def test_scoped_conflicts_and_asset_history_read_only_needed_columns(self):
        with self.sessions.begin() as db:
            db.add_all([
                BusinessGlossary(id=1, glossary_name='收入', business_domain='交易', definition='口径'),
                KnowledgeStandard(id=1, company_id=1, standard_name='命名', standard_type='表', rule_content='规则'),
                MetricDefinition(id=1, company_id=1, metric_code='pay', metric_name='支付', definition='支付',
                                 business_domain='交易', metric_category='原子', calculation_rule='求和',
                                 time_granularity='日'),
                SqlAsset(id=1, environment_id=1, title='示例', sql_type='query', dialect='pg', content='SELECT 1'),
            ])
        with self.sessions() as db:
            statements = []
            conn = db.connection()
            def record(conn, cursor, statement, *args):
                statements.append(statement)

            event.listen(conn, 'before_cursor_execute', record)
            try:
                glossary = BusinessGlossaryService()
                standard = KnowledgeStandardService()
                metric = MetricDefinitionService()
                glossary._validate_duplicate(db, '收入', 1)
                standard._validate_duplicate(db, '命名', '字段', 1)
                metric._validate_duplicate(db, '支付', 'pay', 1, exclude_id=1)
                for service, args, expected in (
                    (glossary, ('收入', None), '口径名称'),
                    (standard, ('命名', '表', 1), '规范类型'),
                    (metric, ('其他', 'pay', 1), '指标编码'),
                    (metric, ('支付', 'other', 1), '指标名称'),
                ):
                    with self.assertRaises(HTTPException) as conflict:
                        service._validate_duplicate(db, *args)
                    self.assertIn(expected, conflict.exception.detail)
                self.assertEqual(len(statements), 7)
                self.assertTrue(all('LIMIT' in statement and 'JOIN' not in statement for statement in statements))
                for history in (SqlWorkspaceService().list_query_runs, SqlWorkspaceService().list_snapshots):
                    statements.clear()
                    self.assertEqual(history(db, 1), [])
                    self.assertNotIn('content', statements[0])
                    with self.assertRaises(HTTPException) as missing:
                        history(db, 999)
                    self.assertEqual(missing.exception.status_code, 404)
            finally:
                event.remove(conn, 'before_cursor_execute', record)

    def test_metadata_lock_reloads_cached_record_before_edit(self):
        with self.sessions.begin() as db:
            db.add(BusinessGlossary(id=1, glossary_name='收入', business_domain='交易', definition='旧口径'))
        repo = BusinessGlossaryService().repo
        with self.sessions() as editor:
            cached = repo.get(editor, 1)
            with self.sessions.begin() as writer:
                writer.get(BusinessGlossary, 1).definition = '新口径'
            self.assertEqual(cached.definition, '旧口径')
            locked = repo.get(editor, 1, lock=True)
            self.assertIs(locked, cached)
            self.assertEqual(locked.definition, '新口径')

    def test_commit_and_failed_write_leave_session_reusable(self):
        with self.sessions.begin() as db:
            db.add(KnowledgeNote(environment_id=1, title='历史复盘', note_type='review',
                                 content='已有记录', source_type='incident_generated'))
        with self.sessions() as db:
            with self.assertRaises(IntegrityError):
                SqlWorkspaceService().create_query_run(db, QueryRunCreate(
                    environment_id=999, run_mode='manual', run_status='ok'))
            self.assertFalse(db.in_transaction())
            service = KnowledgeService()
            note = KnowledgeNoteCreate(environment_id=999, title='记录', note_type='说明', content='正文')
            with self.assertRaises(IntegrityError):
                service.create_note(db, note)
            self.assertFalse(db.in_transaction())
            service.create_note(db, note.model_copy(update={'environment_id': 1}))
        with self.sessions() as db:
            self.assertCountEqual(db.scalars(select(KnowledgeNote.source_type)), ['manual', 'incident_generated'])

    def test_snapshots_refresh_stale_content_and_serialize_numbers(self):
        with self.sessions.begin() as db:
            db.add(SqlAsset(id=1, environment_id=1, title='示例', sql_type='query', dialect='pg', content='SELECT 1'))
        barrier = Barrier(3)

        def snapshot():
            with self.sessions() as db:
                old = db.get(SqlAsset, 1)
                barrier.wait(timeout=5)
                barrier.wait(timeout=5)
                self.assertEqual(old.content, 'SELECT 1')
                SqlWorkspaceService().create_snapshot(db, 1, None)

        with ThreadPoolExecutor(max_workers=2) as pool:
            tasks = [pool.submit(snapshot) for _ in range(2)]
            barrier.wait(timeout=5)
            with self.sessions.begin() as db:
                db.get(SqlAsset, 1).content = 'SELECT 2'
            barrier.wait(timeout=5)
            for task in tasks:
                task.result()
        with self.sessions() as db:
            rows = db.execute(select(SqlSnapshot.version_no, SqlSnapshot.content).order_by(SqlSnapshot.version_no))
            self.assertEqual(rows.all(), [(1, 'SELECT 2'), (2, 'SELECT 2')])
