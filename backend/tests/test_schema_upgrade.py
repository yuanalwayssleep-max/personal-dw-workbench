"""主库升级仅在独立 PostgreSQL schema 中验证。"""
from concurrent.futures import ThreadPoolExecutor
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import create_engine, event

from app.core import schema
from app.core.database import engine


class SchemaUpgradeTest(TestCase):
    def setUp(self):
        name = 'test_upgrade_' + uuid4().hex
        with engine.begin() as conn:
            conn.exec_driver_sql(f'CREATE SCHEMA {name}')
        self.addCleanup(self.drop_schema, name)
        self.db = create_engine(engine.url, connect_args={'options': f'-csearch_path={name}'})
        self.addCleanup(self.db.dispose)

    def drop_schema(self, name):
        with engine.begin() as conn:
            conn.exec_driver_sql(f'DROP SCHEMA {name} CASCADE')

    def test_empty_concurrent_upgrade_and_read_only_startup(self):
        with self.assertRaisesRegex(RuntimeError, r'app\.core\.deployment'):
            schema.check_schema(self.db)
        with ThreadPoolExecutor(2) as pool:
            applied = list(pool.map(schema.initialize_schema, [self.db, self.db]))
        self.assertCountEqual(applied, [[], [v for v, _ in schema.MIGRATIONS]])
        statements = []
        event.listen(self.db, 'before_cursor_execute', lambda conn, cursor, sql, *args: statements.append(sql))
        for _ in range(2):
            schema.check_schema(self.db)
        self.assertTrue(all(sql.strip().startswith(('SELECT', 'SET TRANSACTION READ ONLY')) for sql in statements))
        self.assertEqual(schema.initialize_schema(self.db), [])

    def test_old_database_rollback_retry_and_unknown_version(self):
        with self.db.begin() as conn:
            conn.exec_driver_sql("""CREATE TABLE company (
                id serial PRIMARY KEY, company_name varchar(128) UNIQUE NOT NULL,
                network_mode varchar(32) NOT NULL, note text, created_at timestamp, updated_at timestamp);
                INSERT INTO company(company_name, network_mode) VALUES ('历史公司', '内网')""")

        def interrupt(conn):
            conn.exec_driver_sql("UPDATE t_org_company SET company_name='未完成'")
            raise RuntimeError('模拟升级中断')

        with patch.object(schema, 'MIGRATIONS', (*schema.MIGRATIONS, ('9999', interrupt))):
            with self.assertRaisesRegex(RuntimeError, '模拟升级中断'):
                schema.initialize_schema(self.db)
        with self.db.connect() as conn:
            self.assertIsNone(conn.exec_driver_sql("SELECT to_regclass('t_sys_schema_migration')").scalar())
            self.assertEqual(conn.exec_driver_sql("SELECT company_name FROM company").scalar(), '历史公司')
        schema.initialize_schema(self.db)
        schema.check_schema(self.db)
        with self.db.begin() as conn:
            self.assertEqual(conn.exec_driver_sql("SELECT company_name FROM t_org_company").scalar(), '历史公司')
            conn.exec_driver_sql("INSERT INTO t_sys_schema_migration(version) VALUES ('9999')")
        for fn in (schema.check_schema, schema.initialize_schema):
            with self.assertRaisesRegex(RuntimeError, '版本未知'):
                fn(self.db)

    def test_missing_column_is_not_silently_recreated(self):
        schema.initialize_schema(self.db)
        with self.db.begin() as conn:
            conn.exec_driver_sql('ALTER TABLE t_org_company DROP COLUMN note')
        for fn in (schema.check_schema, schema.initialize_schema):
            with self.assertRaisesRegex(RuntimeError, 't_org_company.note'):
                fn(self.db)

    def test_attachment_incremental_upgrade_rollback_and_history(self):
        schema.initialize_schema(self.db)
        with self.db.begin() as conn:
            run = conn.exec_driver_sql
            # 仅在临时 schema 还原到附件版本之前，保留已有消息。
            run("DROP TABLE t_qa_attachment")
            run("DELETE FROM t_sys_schema_migration WHERE version>='20261223_03'")
            run("INSERT INTO t_qa_conversation (id,title,user_id) VALUES (1,'模拟会话','17')")
            run("""INSERT INTO t_qa_message (conversation_id,role,status,content)
                   VALUES (1,'user','completed','模拟问题')""")

        def interrupt(conn):
            schema._qa_attachment(conn)
            raise RuntimeError("模拟附件升级失败")

        earlier = [(v, fn) for v, fn in schema.MIGRATIONS if v < "20261223_03"]
        with patch.object(schema, "MIGRATIONS", (*earlier, ("20261223_03", interrupt))):
            with self.assertRaisesRegex(RuntimeError, "模拟附件升级失败"):
                schema.initialize_schema(self.db)
        with self.db.connect() as conn:
            self.assertIsNone(conn.exec_driver_sql("SELECT to_regclass('t_qa_attachment')").scalar())
        self.assertEqual(schema.initialize_schema(self.db), [v for v, _ in schema.MIGRATIONS if v >= "20261223_03"])
        self.assertEqual(schema.initialize_schema(self.db), [])
        with self.db.connect() as conn:
            self.assertEqual(conn.exec_driver_sql("SELECT content FROM t_qa_message").scalar(), "模拟问题")
            self.assertEqual(conn.exec_driver_sql("""SELECT count(*) FROM pg_trigger
                WHERE tgrelid='t_qa_attachment'::regclass AND tgname='trg_row_audit'""").scalar(), 1)

    def test_llm_model_upgrade_rollback_retry_and_grants(self):
        schema.initialize_schema(self.db)
        with self.db.begin() as conn:
            run = conn.exec_driver_sql
            run("DROP TABLE t_llm_model_config")
            run("DELETE FROM t_sys_role_permission WHERE permission IN ('llm_model.read','llm_model.manage')")
            run("DELETE FROM t_sys_permission WHERE code IN ('llm_model.read','llm_model.manage')")
            run("DELETE FROM t_sys_schema_migration WHERE version >= '20261223_05'")

        def interrupt(conn):
            schema._llm_model(conn)
            raise RuntimeError('模拟模型升级失败')

        earlier = [(v, fn) for v, fn in schema.MIGRATIONS if v < '20261223_05']
        with patch.object(schema, 'MIGRATIONS', (*earlier, ('20261223_05', interrupt))):
            with self.assertRaisesRegex(RuntimeError, '模拟模型升级失败'):
                schema.initialize_schema(self.db)
        with self.db.connect() as conn:
            self.assertIsNone(conn.exec_driver_sql("SELECT to_regclass('t_llm_model_config')").scalar())
            self.assertEqual(conn.exec_driver_sql("SELECT count(*) FROM t_sys_permission WHERE code='llm_model.manage'").scalar(), 0)
        self.assertEqual(schema.initialize_schema(self.db), [v for v, _ in schema.MIGRATIONS if v >= '20261223_05'])
        self.assertEqual(schema.initialize_schema(self.db), [])
        with self.db.begin() as conn:
            schema._llm_model(conn)
            self.assertEqual(conn.exec_driver_sql("""SELECT role_code,permission FROM t_sys_role_permission
                WHERE permission IN ('llm_model.read','llm_model.manage') ORDER BY permission""").all(),
                [('system_admin', 'llm_model.manage'), ('system_admin', 'llm_model.read')])
            self.assertEqual(conn.exec_driver_sql("""SELECT count(*) FROM pg_trigger
                WHERE tgrelid='t_llm_model_config'::regclass AND tgname='trg_row_audit'""").scalar(), 1)

    def test_legacy_project_ownership(self):
        schema.initialize_schema(self.db)
        with self.db.begin() as conn:
            run = conn.exec_driver_sql
            run("INSERT INTO t_org_company (id,company_name,network_mode) VALUES (1,'测试公司','内网访问')")
            run("""INSERT INTO t_sys_user (id,username,password_hash,role,status,failed_attempts)
                   VALUES (17,'admin','unused','admin','active',0)""")
            run("ALTER TABLE t_project_workspace DISABLE TRIGGER trg_row_audit")
            run("""INSERT INTO t_project_workspace (id,company_id,project_name,created_by,created_at,updated_at) VALUES
                ('proj-1797734250687',1,'A',NULL,now(),now()),('proj-1797739757758',1,'B',NULL,now(),now()),
                ('proj-1797862226864',1,'C','88',now(),now()),('unrelated',1,'D',NULL,now(),now())""")
            run("ALTER TABLE t_project_workspace ENABLE TRIGGER trg_row_audit")
            schema._rbac(conn)
            schema._rbac(conn)
            self.assertEqual(run("SELECT created_by FROM t_project_workspace ORDER BY project_name").scalars().all(),
                             ['17', '17', '88', None])

    def test_retire_requirement_isolated_and_repeatable(self):
        with self.db.begin() as conn:
            run = conn.exec_driver_sql
            run("""
                CREATE TABLE t_req_requirement(id int primary key, idea text);
                INSERT INTO t_req_requirement VALUES(1,'keep');
                CREATE TABLE t_req_requirement_node(id int primary key, ver int);
                CREATE TABLE t_req_output_version(id int primary key, node int REFERENCES t_req_requirement_node);
                ALTER TABLE t_req_requirement_node ADD FOREIGN KEY(ver) REFERENCES t_req_output_version;
                CREATE TABLE t_req_review(id int);
                CREATE TABLE t_req_requirement_event(id int);
                CREATE TABLE t_sys_permission(code text);
                INSERT INTO t_sys_permission VALUES('requirement.read'),('agent.requirement');
                CREATE TABLE t_sys_role_permission(permission text);
                INSERT INTO t_sys_role_permission SELECT code FROM t_sys_permission;
                CREATE TABLE t_agent_run(run_id int,source_type text);
                INSERT INTO t_agent_run VALUES(1,'requirement'),(2,'workbench_design'),(3,'data_qa');
                CREATE TABLE t_agent_model_call AS SELECT run_id,run_id AS request_id FROM t_agent_run;
                CREATE TABLE t_agent_model_log AS SELECT request_id FROM t_agent_model_call;
                CREATE TABLE checkpoints(thread_id text);
                INSERT INTO checkpoints VALUES('requirement:1'),('workbench:1'),('data-qa:1');
                CREATE TABLE checkpoint_writes AS TABLE checkpoints;
                CREATE TABLE checkpoint_blobs AS TABLE checkpoints;
            """)
            tx = conn.begin_nested()
            schema._retire_requirement_page(conn)
            tx.rollback()
            self.assertEqual(run("SELECT count(*) FROM checkpoints").scalar(), 3)
            self.assertIsNotNone(run("SELECT to_regclass('t_req_requirement_node')").scalar())
            for _ in range(2):
                schema._retire_requirement_page(conn)
            self.assertEqual(run("SELECT * FROM t_req_requirement").all(), [(1, 'keep')])
            self.assertEqual(run("SELECT count(*) FROM t_agent_model_call").scalar(), 3)
            self.assertEqual(run("SELECT request_id FROM t_agent_model_log ORDER BY 1").scalars().all(), [2, 3])
            for table in ('checkpoints', 'checkpoint_writes', 'checkpoint_blobs'):
                self.assertEqual(run(f"SELECT thread_id FROM {table} ORDER BY 1").scalars().all(),
                                 ['data-qa:1', 'workbench:1'])
            self.assertEqual(run("SELECT permission FROM t_sys_role_permission").scalars().all(), ['agent.requirement'])


class EnvironmentSelectionTest(TestCase):
    def setUp(self):
        self.enterContext(patch.dict("os.environ", {}, clear=True))
        self.dev = self.urls("dev", "sample_dev")
        self.prod = self.urls("prod", "sample")

    @staticmethod
    def urls(prefix, database):
        endpoint = f"tester:private-value@localhost:5432/{database}"
        return {f"{prefix}_database_url": "postgresql+psycopg2://" + endpoint,
                f"{prefix}_psycopg_database_url": "postgresql://" + endpoint}

    def test_selected_connections_and_workspace(self):
        from app.core.config import Settings
        dev = Settings(_env_file=None, app_env="dev", **self.dev, **self.prod)
        prod = Settings(_env_file=None, app_env="prod", **self.prod)
        self.assertEqual(dev.database_url, self.dev["dev_database_url"])
        self.assertEqual(prod.psycopg_database_url.get_secret_value(), self.prod["prod_psycopg_database_url"])
        self.assertIsNone(dev.prod_database_url)
        self.assertNotEqual(dev.development_root, prod.development_root)
        self.assertNotEqual(dev.attachment_root, prod.attachment_root)
        self.assertEqual(prod.attachment_root, prod.development_root.parent / "qa-attachments")
        custom = Settings(_env_file=None, app_env="dev", **self.dev,
                          qa_attachment_root="/data/prod/qa", dev_qa_attachment_root="/data/dev/qa")
        self.assertEqual(str(custom.attachment_root), "/data/dev/qa")
        self.assertNotIn("private-value", repr(dev))

    def test_reject_unknown_missing_mixed_or_production_targets(self):
        from app.core.config import Settings
        from pydantic import ValidationError
        for values in (
            self.dev, dict(self.dev, app_env="other"), dict(self.prod, app_env="dev"),
            dict(self.dev, app_env="prod"), dict(self.dev, app_env="dev", dev_database_url=""),
            dict(self.dev, app_env="dev", dev_psycopg_database_url=self.prod["prod_psycopg_database_url"]),
            dict(self.urls("dev", "personal_dw_workbench"), app_env="dev"),
            dict(self.urls("dev", "sample"), app_env="dev", **self.prod),
            dict(self.dev, app_env="dev", dev_development_root="/data/shared", prod_development_root="/data/shared"),
            dict(self.dev, app_env="dev", dev_qa_attachment_root="/data/qa", qa_attachment_root="/data/qa"),
        ):
            with self.assertRaises(ValidationError) as error:
                Settings(_env_file=None, **values)
            self.assertNotIn("private-value", str(error.exception))
