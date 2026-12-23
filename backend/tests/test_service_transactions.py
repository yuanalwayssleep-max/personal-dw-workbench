"""多表写入必须和历史记录一起提交，失败后原 Session 可以继续使用。"""
from unittest.mock import patch

from sqlalchemy import select

from app.modules.auth.models import Permission, Role, RolePermission
from app.modules.code_repository.models import CodeRepo
from app.modules.company.schemas import CompanyUpsert
from app.modules.company.service import CompanyService
from app.modules.history.models import EntityChangeLog
from app.modules.knowledge.glossary_schemas import BusinessGlossaryCreate
from app.modules.knowledge.glossary_service import BusinessGlossaryService
from app.modules.knowledge.metric_schemas import MetricDefinitionCreate
from app.modules.knowledge.metric_service import MetricDefinitionService
from app.modules.knowledge.standard_schemas import KnowledgeStandardCreate
from app.modules.knowledge.standard_service import KnowledgeStandardService
from app.modules.project.models import WorkspaceProject
from app.modules.project.schemas import WorkspaceProjectCreate
from app.modules.project.service import ProjectService
from app.modules.warehouse.schemas import WarehouseModelCreate
from app.modules.warehouse.service import WarehouseModelService
from tests.test_environment_and_incident import WorkspaceTest


class ServiceTransactionsTest(WorkspaceTest):
    def test_optional_project_repository_access_and_removal(self):
        permissions = ('project.create', 'project.update', 'project.read')
        with self.sessions.begin() as db:
            db.add(Role(code='user', name='测试用户'))
            db.add_all(Permission(code=key) for key in (*permissions, 'repo.read'))
            db.add_all(CodeRepo(id=i, repo_url=f'https://example.org/{i}', project_desc='同名仓库')
                       for i in (1, 2))
            db.flush()
            db.add_all(RolePermission(role_code='user', permission=key) for key in permissions)
        projects = '/api/v1/projects'
        options = '/api/v1/code-repo/options'
        body = dict(name='订单', companyName='测试公司')
        self.assertEqual(self.client.get(options).status_code, 403)
        self.assertEqual(self.client.post(projects, json=dict(body, id='p', repoId=1)).status_code, 403)
        created = self.client.post(projects, json=dict(body, id='p'))
        self.assertIsNone(created.json()['data']['repoId'])
        with self.sessions.begin() as db:
            db.add(RolePermission(role_code='user', permission='repo.read'))
        items = self.client.get(options).json()['data']['items']
        self.assertEqual([r['id'] for r in items], [1, 2])
        self.assertEqual(set(items[0]), {'id', 'projectDesc', 'repoUrl'})
        url = projects + '/p'
        self.assertEqual(self.client.put(url, json=dict(body, repoId=999)).status_code, 400)
        for value in (1, 2, None, 1):
            result = self.client.put(url, json=dict(body, repoId=value))
            self.assertEqual(result.json()['data']['repoId'], value)
            self.assertEqual(self.client.get(projects).json()['data']['items'][0]['repoId'], value)
        with self.sessions.begin() as db:
            db.delete(db.get(RolePermission, ('user', 'repo.read')))
        self.assertIsNone(self.client.get(projects).json()['data']['items'][0]['repoId'])
        self.assertEqual(self.client.put(url, json=dict(body, repoId=None)).status_code, 403)
        self.assertEqual(self.client.put(url, json=body).status_code, 200)
        with self.sessions.begin() as db:
            self.assertEqual(db.get(WorkspaceProject, 'p').repo_id, 1)
            db.delete(db.get(CodeRepo, 1))
        with self.sessions() as db:
            self.assertIsNone(db.get(WorkspaceProject, 'p').repo_id)

    def test_failure_during_result_creation_leaves_no_history_or_project(self):
        service = ProjectService()
        payload = WorkspaceProjectCreate(id='p', name='订单', companyName='测试公司')
        with self.sessions() as db:
            with patch.object(service, '_to_read', side_effect=RuntimeError('组装响应失败')):
                with self.assertRaisesRegex(RuntimeError, '组装响应'):
                    service.create_project(db, payload)
            self.assertFalse(db.in_transaction())
            with self.sessions() as observer:
                self.assertIsNone(observer.get(WorkspaceProject, 'p'))
                self.assertIsNone(observer.scalar(select(EntityChangeLog)))
            self.assertEqual(service.create_project(db, payload).name, '订单')
            self.assertFalse(db.in_transaction())
            service.delete_project(db, 'p')
        with self.sessions() as db:
            self.assertCountEqual(db.scalars(select(EntityChangeLog.action)), ['create', 'delete'])

    def test_failed_company_commit_can_be_retried(self):
        service = CompanyService()
        payload = CompanyUpsert(companyName='新公司', networkModes=['内网'])
        with self.sessions() as db:
            with patch.object(db, 'commit', side_effect=RuntimeError('提交失败')):
                with self.assertRaisesRegex(RuntimeError, '提交失败'):
                    service.update_company(db, '测试公司', payload)
            self.assertFalse(db.in_transaction())
            self.assertEqual(service.update_company(db, '测试公司', payload).companyName, '新公司')
            self.assertFalse(db.in_transaction())
        with self.sessions() as db:
            self.assertEqual(db.scalars(select(EntityChangeLog.action)).all(), ['update'])

    def test_link_replacement_and_history_failure(self):
        with self.sessions.begin() as db:
            db.add_all([WorkspaceProject(id=k, project_name=k, company_id=1) for k in ('p', 'q')])
        items = [
            (BusinessGlossaryService(), 'glossary', BusinessGlossaryCreate,
             dict(glossary_name='金额', business_domain='交易', definition='实付')),
            (KnowledgeStandardService(), 'standard', KnowledgeStandardCreate,
             dict(standard_name='命名', standard_type='表', rule_content='小写')),
            (MetricDefinitionService(), 'metric', MetricDefinitionCreate,
             dict(metric_name='支付', metric_code='pay', field_type='金额', business_domain='交易',
                  metric_category='原子', definition='实付', calculation_rule='求和', time_granularity='日')),
            (WarehouseModelService(), 'model', WarehouseModelCreate,
             dict(id=1, model_code='orders', model_name='订单', model_database_name='dw', model_table_name='orders',
                  model_business_domain='交易', model_data_domain='订单', layer='dwd', subject_domain='交易',
                  model_type='明细', storage_type='表', table_description='订单', owner='开发', status='草稿',
                  schedule_cycle='天', refresh_mode='增量')),
        ]
        for service, entity, schema, values in items:
            with self.subTest(entity=entity), self.sessions(expire_on_commit=False) as db:
                payload = schema(company_name='测试公司', project_ids=['p'], **values)
                saved = getattr(service, 'create_' + entity)(db, payload)
                self.assertEqual(saved.project_ids, ['p'])
                self.assertFalse(db.in_transaction())
                update = getattr(service, 'update_' + entity)
                changed = payload.model_copy(update={'project_ids': ['q']})
                with patch.object(service.history_service, 'log', side_effect=RuntimeError('历史写入失败')):
                    with self.assertRaisesRegex(RuntimeError, '历史写入'):
                        update(db, saved.id, changed)
                self.assertFalse(db.in_transaction())
                with self.sessions() as observer:
                    self.assertEqual(getattr(service, 'get_' + entity)(observer, saved.id).project_ids, ['p'])
                result = update(db, saved.id, changed)
                self.assertEqual((result.project_ids, result.project_names), (['q'], ['q']))
                self.assertFalse(db.in_transaction())
                getattr(service, 'delete_' + entity)(db, saved.id)
        with self.sessions() as db:
            self.assertCountEqual(db.scalars(select(EntityChangeLog.action)), ['create', 'update', 'delete'] * 4)
