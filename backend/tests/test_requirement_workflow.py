"""三节点文档流程回归；写入隔离schema并在测试结束回滚。"""
from unittest import TestCase
from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from app.core.database import Base, engine
import app.models
from app.models.company import Company
from app.models.project import WorkspaceProject
from app.models.requirement import RequirementEvent, RequirementOutputVersion, RequirementReview, RequirementNode
from app.schemas.requirement import RequirementCreate, RequirementCommand, RequirementUpdate
from app.services.requirement_service import RequirementService
from app.services.requirement_templates import CODES, PROPOSAL_CODE, TEMPLATE_MAP


class RequirementWorkflowTest(TestCase):
    def setUp(self):
        connection = engine.connect()
        self.addCleanup(connection.close)
        transaction = connection.begin()
        self.addCleanup(transaction.rollback)
        schema = 'test_requirement_' + uuid4().hex
        connection.exec_driver_sql(f'CREATE SCHEMA {schema}')
        connection.exec_driver_sql(f'SET LOCAL search_path TO {schema}')
        Base.metadata.create_all(connection)
        self.db = Session(connection, join_transaction_mode='create_savepoint')
        self.addCleanup(self.db.close)
        self.db.add(Company(company_name='甲'))
        self.db.flush()
        self.company = self.db.scalar(select(Company))
        self.db.add(WorkspaceProject(id='p', project_name='订单', company_id=self.company.id))
        self.db.commit()
        self.service = RequirementService()
        self.payload = RequirementCreate(title='渠道分析', owner='审核人', background='渠道差异', idea='按渠道统计订单',
            company_name='甲', project_id='p', idempotency_key=uuid4().hex)
        self.result = self.service.create(self.db, self.payload)

    def update_payload(self, **overrides):
        node = self.result['nodes'][0]
        values = dict(expected_revision=self.result['revision'], idempotency_key=uuid4().hex,
            operator='编辑人', sections={'prompt': '具体的文本说明'}, output_version_id=node['current_output_version_id'])
        values.update(overrides)
        return RequirementUpdate(**values)

    def test_queued_states_active_guard_and_idempotency(self):
        from app.services.requirement_pipeline_service import RequirementPipelineService
        pipeline = RequirementPipelineService()
        payload = self.update_payload()
        self.result, event = pipeline.start(self.db, self.result['id'], PROPOSAL_CODE, payload)
        self.assertEqual([n['status'] for n in self.result['nodes']], ['completed','queued','queued','queued'])
        again, next_event = pipeline.start(self.db, self.result['id'], PROPOSAL_CODE, payload)
        self.assertIsNone(next_event)
        self.assertEqual(again['revision'], self.result['revision'])
        with self.assertRaises(HTTPException) as conflict:
            pipeline.start(self.db, self.result['id'], PROPOSAL_CODE, self.update_payload())
        self.assertEqual(conflict.exception.status_code, 409)
        self.assertEqual(self.db.scalar(select(func.count()).select_from(RequirementOutputVersion)), 1)

    def test_archive_marks_completed_and_preserves_node_text(self):
        command = RequirementCommand(expected_revision=self.result['revision'],
            idempotency_key=uuid4().hex, operator='编辑人')
        before = self.result['nodes'][0]['draft_sections']
        result = self.service.command(self.db, self.result['id'], None, 'archive', command)
        self.assertEqual(result['status'], 'completed')
        self.assertEqual(result['nodes'][0]['draft_sections'], before)
        self.assertEqual(result['nodes'][0]['status'], 'idle')
        again = self.service.command(self.db, self.result['id'], None, 'archive', command)
        self.assertEqual(again['revision'], result['revision'])
        counts = self.service.list(self.db, '甲', 'p', None, None, None, 1, 1, 'business')
        self.assertEqual((counts['completed_total'], counts['total']), (1, 1))
        with self.assertRaises(HTTPException) as stale:
            self.service.command(self.db, result['id'], None, 'archive',
                command.model_copy(update={'idempotency_key': uuid4().hex}))
        self.assertEqual(stale.exception.status_code, 409)
        self.db.rollback()

    def test_archive_completion_migration_preserves_only_actual_archives(self):
        from pathlib import Path
        from app.models.requirement import Requirement
        req = self.db.get(Requirement, self.result['id'])
        req.status = 'completed'
        self.db.commit()
        sql = (Path(__file__).resolve().parents[2] / 'sql/postgresql/migrate_requirement_archive_completion.sql').read_text()
        self.db.connection().exec_driver_sql(sql)
        self.db.expire_all()
        result = self.service.detail(self.db, req.id)
        self.assertEqual(result['status'], 'idle')
        result = self.service.command(self.db, req.id, None, 'archive', RequirementCommand(
            expected_revision=result['revision'], idempotency_key=uuid4().hex, operator='编辑人'))
        self.db.connection().exec_driver_sql(sql)
        self.db.expire_all()
        self.assertEqual(self.service.detail(self.db, req.id)['status'], 'completed')
        self.db.add(RequirementEvent(requirement_id=req.id, node_code=PROPOSAL_CODE, event_type='update',
            operator='编辑人', idempotency_key=uuid4().hex, request_payload={}, details={}))
        self.db.flush()
        self.db.connection().exec_driver_sql(sql)
        self.db.expire_all()
        result = self.service.detail(self.db, req.id)
        self.assertEqual(result['status'], 'idle')
        revision = result['revision']
        self.db.connection().exec_driver_sql(sql)
        self.db.expire_all()
        self.assertEqual(self.service.detail(self.db, req.id)['revision'], revision)

    def test_completed_counts_cover_all_pages_scope_search_and_soft_delete(self):
        from app.models.requirement import Requirement
        for index, category, status in [(1, 'business', 'completed'), (2, 'business', 'archived'),
                (3, 'data', 'completed'), (4, 'business', 'completed')]:
            item = self.service.create(self.db, RequirementCreate(title=f'计数需求{index}',
                company_name='甲', project_id='p', category=category, idempotency_key=uuid4().hex))
            row = self.db.get(Requirement, item['id'])
            row.status = status
            if index == 4:
                from datetime import datetime
                row.deleted_at = datetime.utcnow()
            self.db.commit()
        result = self.service.list(self.db, '甲', 'p', None, None, None, 1, 1, 'business')
        self.assertEqual(len(result['items']), 1)
        self.assertEqual((result['completed_total'], result['total']), (2, 3))
        result = self.service.list(self.db, '甲', 'p', '计数需求1', None, None, 1, 20, 'business')
        self.assertEqual((result['completed_total'], result['total']), (1, 1))
        result = self.service.list(self.db, '甲', 'p', None, None, None, 1, 20, 'data')
        self.assertEqual((result['completed_total'], result['total']), (1, 1))
        result = self.service.list(self.db, '乙', None, None, None, None, 1, 20, 'business')
        self.assertEqual((result['completed_total'], result['total']), (0, 0))

    def test_archive_rejected_during_pipeline(self):
        from app.services.requirement_pipeline_service import RequirementPipelineService
        self.result, _ = RequirementPipelineService().start(self.db, self.result['id'],
            PROPOSAL_CODE, self.update_payload())
        with self.assertRaises(HTTPException) as conflict:
            self.service.command(self.db, self.result['id'], None, 'archive', RequirementCommand(
                expected_revision=self.result['revision'], idempotency_key=uuid4().hex, operator='编辑人'))
        self.assertEqual(conflict.exception.status_code, 409)
        self.db.rollback()

    def test_generation_rejects_stale_completion(self):
        from app.services.requirement_pipeline_service import RequirementPipelineService
        from app.services.requirement_generation_service import RequirementGenerationService
        from app.schemas.requirement import RequirementGenerate
        self.result, event = RequirementPipelineService().start(self.db, self.result['id'], PROPOSAL_CODE, self.update_payload())
        generation = RequirementGenerationService()
        prepared = generation.prepare(self.db, self.result['id'], CODES[0],
            RequirementGenerate(expected_revision=self.result['revision'], operator='系统', idempotency_key=uuid4().hex), event)
        self.service.get(self.db, self.result['id']).revision += 1
        self.db.commit()
        with self.assertRaises(HTTPException) as conflict:
            generation.complete(self.db, prepared, {p['key']: '过期结果' for p in TEMPLATE_MAP[CODES[0]]['sections']})
        self.assertEqual(conflict.exception.status_code, 409)
        self.db.rollback()
        self.assertEqual(self.db.scalar(select(func.count()).select_from(RequirementOutputVersion)), 1)

    def test_migration_preserves_history_and_is_repeatable(self):
        from pathlib import Path
        from app.services.requirement_pipeline_service import RequirementPipelineService
        self.result, event = RequirementPipelineService().start(self.db, self.result['id'], PROPOSAL_CODE, self.update_payload())
        node = self.service.nodes(self.db, self.result['id'])[0]
        self.db.add(RequirementReview(node_id=node.id, output_version_id=node.current_output_version_id,
            input_version_ids={}, decision='approve', checklist={}, reviewer='历史人员', comment='历史记录'))
        self.db.commit()
        self.db.connection().exec_driver_sql('ALTER TABLE requirement_node DROP CONSTRAINT ck_requirement_node_status')
        self.db.connection().exec_driver_sql('ALTER TABLE requirement DROP CONSTRAINT ck_requirement_status')
        for node, state in zip(self.service.nodes(self.db, self.result['id']), ['approved','draft','pending_review','rejected']):
            node.status = state
        self.service.get(self.db, self.result['id']).status = 'in_progress'
        self.db.flush()
        migration = (Path(__file__).resolve().parents[2] / 'sql/postgresql/migrate_requirement_automatic_execution.sql').read_text()
        self.db.connection().exec_driver_sql(migration)
        self.db.expire_all()
        self.result = self.service.detail(self.db, self.result['id'])
        self.assertEqual([n['status'] for n in self.result['nodes']], ['completed','idle','idle','idle'])
        self.assertEqual(self.result['status'], 'idle')
        self.db.connection().exec_driver_sql(migration)
        self.db.expire_all()
        self.assertEqual(self.service.detail(self.db,self.result['id'])['nodes'][0]['status'], 'completed')
        self.assertEqual(self.db.scalar(select(func.count()).select_from(RequirementOutputVersion)), 1)
        self.assertEqual(self.db.scalar(select(func.count()).select_from(RequirementReview)), 1)

    def test_three_stage_proposal_backfill(self):
        from pathlib import Path
        nodes = self.service.nodes(self.db, self.result['id'])
        self.db.delete(nodes[0])
        for n in nodes[1:]:
            n.sort_order -= 1
        self.db.flush()
        migration = (Path(__file__).resolve().parents[2] / 'sql/postgresql/add_requirement_proposal.sql').read_text()
        self.db.connection().exec_driver_sql(migration)
        self.db.connection().exec_driver_sql(migration)
        self.db.expire_all()
        nodes = self.service.nodes(self.db, self.result['id'])
        self.assertEqual([n.sort_order for n in nodes], [1,2,3,4])
        self.assertEqual(nodes[0].status, 'completed')
        self.assertIsNotNone(nodes[0].current_output_version_id)
        self.assertEqual(self.db.scalar(select(func.count()).select_from(RequirementOutputVersion)), 1)

class RequirementSchemaScriptTest(TestCase):
    def test_empty_database_script_matches_orm(self):
        from pathlib import Path
        from sqlalchemy import inspect
        sql = (Path(__file__).resolve().parents[2] / 'sql/postgresql/schema.sql').read_text()
        schema = 'test_requirement_ddl_' + uuid4().hex
        sql = sql.replace('\nBEGIN;\n', '\n').replace('\nCOMMIT;', '\n')
        sql = sql.replace('SET LOCAL search_path TO public;', f'SET LOCAL search_path TO {schema};')
        sql = sql.replace('COMMENT ON TABLE public.', f'COMMENT ON TABLE {schema}.')
        sql = sql.replace('COMMENT ON COLUMN public.', f'COMMENT ON COLUMN {schema}.')
        with engine.connect() as connection:
            transaction = connection.begin()
            try:
                connection.exec_driver_sql(f'CREATE SCHEMA {schema}')
                connection.exec_driver_sql(sql)
                inspector = inspect(connection)
                self.assertEqual(set(inspector.get_table_names(schema=schema)), set(Base.metadata.tables))
                for name, table in Base.metadata.tables.items():
                    self.assertEqual({c['name'] for c in inspector.get_columns(name,schema=schema)},set(table.c.keys()),name)
            finally:
                transaction.rollback()
