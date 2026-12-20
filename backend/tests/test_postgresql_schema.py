"""PostgreSQL 回归测试。所有写入只发生在事务内新建的独立 schema。"""

from unittest import TestCase
from uuid import uuid4

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import Base, engine
from app.models.company import Company
from app.models.incident import IncidentCard, TraceStep
from app.models.knowledge import MetricDefinition
from app.models.sql_asset import SqlAsset, SqlSnapshot
from app.schemas.company import CompanyUpsert
from app.schemas.environment import EnvironmentCreate
from app.schemas.project import WorkspaceProjectCreate
from app.schemas.sql_asset import QueryRunCreate, SqlAssetCreate, SqlAssetUpdate
from app.services.company_service import CompanyService
from app.services.environment_service import EnvironmentService
from app.services.project_service import ProjectService
from app.services.sql_workspace_service import SqlWorkspaceService


class PostgresSchemaTest(TestCase):
    def setUp(self):
        connection = engine.connect()
        self.addCleanup(connection.close)
        transaction = connection.begin()
        self.addCleanup(transaction.rollback)
        schema = "test_workbench_" + uuid4().hex
        connection.exec_driver_sql(f"CREATE SCHEMA {schema}")
        connection.exec_driver_sql(f"SET LOCAL search_path TO {schema}")
        Base.metadata.create_all(connection)
        self.assertEqual(set(inspect(connection).get_table_names(schema=schema)), set(Base.metadata.tables))
        self.db = Session(connection, join_transaction_mode="create_savepoint")
        self.addCleanup(self.db.close)
        self.companies = CompanyService()
        self.companies.create_company(self.db, CompanyUpsert(companyName="甲", networkModes=["内网"]))
        self.company_id = self.db.scalar(select(Company.id))
        self.env = EnvironmentService().create_environment(
            self.db,
            EnvironmentCreate(
                company_name="甲", environment_code="prod", environment_name="生产",
                environment_type="系统", network_mode="内网", dialect="PostgreSQL",
                timezone="Asia/Shanghai", query_portal_url="https://example.com/query",
            ),
        )

    def test_rename_preserves_links_and_history(self):
        projects = ProjectService()
        projects.create_project(
            self.db, WorkspaceProjectCreate(id="p", name="订单", companyName="甲", environmentIds=[self.env.id])
        )
        self.companies.update_company(self.db, "甲", CompanyUpsert(companyName="乙", networkModes=["内网"]))
        row = projects.list_projects(self.db)[0]
        self.assertEqual((row.companyName, row.environmentIds), ("乙", [self.env.id]))
        self.assertEqual((self.env.company_id, self.env.company_name), (self.company_id, "乙"))
        self.assertEqual(self.env.entrypoints[0]["entry_url"], "https://example.com/query")
        self.assertEqual(len(self.companies.list_history(self.db, "乙")), 2)

    def test_metric_code_unique_within_scope_including_null(self):
        def metric(owner, name):
            return MetricDefinition(
                company_id=owner, metric_code="cnt", metric_name=name, business_domain="交易",
                metric_category="规模", definition="订单数", calculation_rule="count(*)", time_granularity="日",
            )

        self.db.add_all([metric(self.company_id, "公司指标"), metric(None, "通用指标")])
        self.db.flush()
        for owner in (None, self.company_id):
            with self.assertRaises(IntegrityError) as conflict, self.db.begin_nested():
                self.db.add(metric(owner, "重复编码"))
                self.db.flush()
            self.assertEqual(conflict.exception.orig.diag.constraint_name, "uq_company_metric_code")

    def test_versions_runs_and_trace_numbers(self):
        asset = SqlAsset(environment_id=self.env.id, title="检查", sql_type="debug", content="SELECT 1", dialect="sql")
        incident = IncidentCard(environment_id=self.env.id, title="异常", incident_type="quality")
        self.db.add_all([asset, incident])
        self.db.flush()
        service = SqlWorkspaceService()
        for number in (1, 2):
            self.assertEqual(service.create_snapshot(self.db, asset.id, None).version_no, number)
        service.create_query_run(
            self.db,
            QueryRunCreate(environment_id=self.env.id, sql_asset_id=asset.id, run_mode="manual", run_status="ok"),
        )
        self.assertEqual(len(service.list_query_runs(self.db, asset.id)), 1)
        self.db.add(TraceStep(incident_id=incident.id, step_no=1, action_type="sql", action_desc="检查"))
        self.db.flush()
        for duplicate, constraint in [
            (SqlSnapshot(sql_asset_id=asset.id, version_no=1, content="SELECT 2"), "uq_sql_snapshot_version"),
            (TraceStep(incident_id=incident.id, step_no=1, action_type="sql", action_desc="重复"), "uq_trace_step_number"),
        ]:
            with self.assertRaises(IntegrityError) as conflict, self.db.begin_nested():
                self.db.add(duplicate)
                self.db.flush()
            self.assertEqual(conflict.exception.orig.diag.constraint_name, constraint)

    def test_sql_management_round_trip(self):
        service = SqlWorkspaceService()
        sql = "  -- 核对分区\nSELECT '${biz_date}';\n"
        fields = dict(title="  分区查询  ", sql_type="analysis", content=sql, dialect="Hive")
        asset = service.create_sql_asset(
            self.db, SqlAssetCreate(**fields, environment_id=self.env.id, tags={"source": "test"})
        )
        self.assertEqual((asset.title, asset.content), ("分区查询", sql))
        service.update_favorite(self.db, asset.id, True)
        version = asset.updated_at
        edit = SqlAssetUpdate(**{**fields, "content": "SELECT 2"}, expected_updated_at=version)
        saved = service.update_sql_asset(self.db, asset.id, edit)
        self.assertTrue(saved.is_favorite)
        self.assertEqual(saved.tags, {"source": "test"})
        with self.assertRaises(HTTPException) as conflict:
            service.update_sql_asset(self.db, saved.id, edit)
        self.assertEqual(conflict.exception.status_code, 409)
        self.db.rollback()
        copy = service.create_sql_asset(self.db, SqlAssetCreate(**fields, environment_id=self.env.id))
        self.assertFalse(copy.is_favorite)
        self.assertNotEqual(asset.id, copy.id)
        self.assertEqual(service.get_sql_asset(self.db, asset.id).content, "SELECT 2")

    def test_sql_management_same_title_across_environments(self):
        service = SqlWorkspaceService()
        other = EnvironmentService().create_environment(
            self.db,
            EnvironmentCreate(
                company_name="甲", environment_code="dev", environment_name="开发",
                environment_type="系统", network_mode="内网", dialect="PostgreSQL",
                timezone="Asia/Shanghai", query_portal_url="https://example.com/dev",
            ),
        )
        common = dict(title="日汇总", sql_type="analysis", dialect="PostgreSQL")
        first = service.create_sql_asset(
            self.db, SqlAssetCreate(**common, environment_id=self.env.id, content="SELECT 1")
        )
        second = service.create_sql_asset(
            self.db, SqlAssetCreate(**common, environment_id=other.id, content="SELECT 2")
        )
        second.updated_at = first.updated_at
        self.db.flush()
        self.assertEqual([row.id for row in service.list_sql_assets(self.db)], [second.id, first.id])
        service.update_sql_asset(self.db, first.id, SqlAssetUpdate(**common, content="SELECT 3"))
        self.assertEqual(
            [(row.environment_id, row.content) for row in service.list_sql_assets(self.db)],
            [(self.env.id, "SELECT 3"), (other.id, "SELECT 2")],
        )

    def test_sql_management_validation(self):
        fields = dict(title="SQL", sql_type="debug", content="SELECT 1", dialect="Hive")
        for bad in ({"title": " "}, {"title": "x" * 257}, {"content": " \n "}, {"dialect": "  "}):
            with self.assertRaises(ValidationError):
                SqlAssetUpdate(**{**fields, **bad})
        with self.assertRaises(HTTPException) as invalid:
            SqlWorkspaceService().create_sql_asset(self.db, SqlAssetCreate(**fields, environment_id=987654))
        self.assertEqual(invalid.exception.status_code, 404)
