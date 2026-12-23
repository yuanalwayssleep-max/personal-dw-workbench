"""真实 PostgreSQL 隔离验证，绝不把测试记录写到业务 schema。"""
from unittest import TestCase

import psycopg
from sqlalchemy.orm import Session

import app.models
from app.core.database import Base, engine, bind_actor
from app.modules.workbench.store import check_workbench, open_store
from app.core.deployment import SQL_ROOT, initialize_workbench
from tests.workbench_postgres import isolated_schema


class DatabaseDesignTest(TestCase):
    def setUp(self):
        self.schema = isolated_schema(self)
        self.url = engine.url.set(drivername="postgresql").render_as_string(hide_password=False)

    def test_orm_upgrade_comments_and_actor_isolation(self):
        with engine.begin() as conn:
            run = conn.exec_driver_sql
            run(f"CREATE SCHEMA {self.schema}")
            run(f"SET LOCAL search_path TO {self.schema}")
            Base.metadata.create_all(conn)
            run("ALTER TABLE t_agent_prompt RENAME TO t_prompt")
            run("ALTER INDEX ix_agent_prompt_create_time RENAME TO idx_create_time")
            run("""INSERT INTO t_prompt (cat_l1_id,cat_l1_name,cat_l2_id,cat_l2_name,content,
                   create_by,create_time,update_time) VALUES ('a','a','b','b','旧提示词','7',now(),now())""")
            run("CREATE TABLE t_agent_prompt (LIKE t_prompt)")
            for _ in range(2):
                for name in ("migrations/rename_prompt.sql", "maintenance/business_metadata.sql", "maintenance/table_standards.sql"):
                    run((SQL_ROOT / name).read_text(), execution_options={"no_parameters": True})
            self.assertEqual(run("SELECT content,created_by FROM t_agent_prompt").one(), ("旧提示词", "7"))
            missing = run("""SELECT t.relname FROM pg_class t JOIN pg_attribute a ON a.attrelid=t.oid
                WHERE t.relnamespace=current_schema()::regnamespace AND t.relkind='r'
                AND a.attnum>0 AND NOT a.attisdropped GROUP BY t.oid
                HAVING obj_description(t.oid,'pg_class') IS NULL OR bool_or(col_description(t.oid,a.attnum) IS NULL)
                OR count(*) FILTER (WHERE a.attname IN ('created_at','updated_at','created_by','updated_by'))<>4
                OR NOT EXISTS (SELECT FROM pg_index WHERE indrelid=t.oid AND indisprimary AND indisvalid)""")
            self.assertEqual(missing.all(), [])
            with Session(conn, join_transaction_mode="create_savepoint") as session:
                bind_actor(session, "42")
                row = run("""INSERT INTO t_org_company(company_name,network_mode) VALUES ('测试','内网')
                             RETURNING created_at,created_by,updated_by""").one()
                self.assertEqual(row[1:], ("42", "42"))
                session.rollback()
            self.assertFalse(run("SELECT current_setting('app.actor_id',true)").scalar())
            run("INSERT INTO t_org_company(company_name,network_mode) VALUES ('测试','内网')")
            run("SELECT set_config('app.actor_id','13',true)")
            self.assertEqual(run("""UPDATE t_org_company SET note='修改'
                          RETURNING created_by,updated_by,updated_at>=created_at""").one(), ("system", "13", True))

    def legacy(self, attempt):
        with psycopg.connect(self.url) as db:
            db.execute(f"CREATE SCHEMA {self.schema}")
            db.execute(f"SET LOCAL search_path TO {self.schema}")
            db.execute("""CREATE TABLE tasks(id text primary key, owner text, body json,
                        dev_server_id bigint,dev_server_name text)""")
            body = dict(id="key", owner="7", name="开发任务", revision=2, status="completed",
                        project_id="p", created_at="2026-01-01T00:00:00+00:00", updated_at="2026-01-02T00:00:00+00:00",
                        stages=[dict(code="analysis", name="分析", status="completed", attempts=[], steps=[
                            dict(code="product", name="产品", status="completed",
                                 attempts=[dict(number=attempt, status="completed", summary="旧交付")])])])
            db.execute("INSERT INTO tasks(id,owner,body) VALUES ('key','7',%s)", (psycopg.types.json.Json(body),))

    def test_read_only_workbench_and_exclusive_upgrade(self):
        for action in (check_workbench, open_store):
            with self.assertRaisesRegex(RuntimeError, '--scope workbench'):
                action(self.schema)
        with psycopg.connect(self.url) as db:
            self.assertIsNone(db.execute('SELECT to_regnamespace(%s)', (self.schema,)).fetchone()[0])
        initialize_workbench(self.schema)
        with open_store(self.schema):
            check_workbench(self.schema)
            with self.assertRaisesRegex(RuntimeError, '已有后端实例'):
                initialize_workbench(self.schema)

    def test_invalid_legacy_rolls_back_rename_and_data(self):
        self.legacy(2)
        with self.assertRaisesRegex(ValueError, "轮次"):
            initialize_workbench(self.schema)
        with psycopg.connect(self.url) as db:
            db.execute(f"SET LOCAL search_path TO {self.schema}")
            self.assertIsNone(db.execute("SELECT to_regclass('t_dev_task')").fetchone()[0])
            self.assertEqual(db.execute("SELECT body->>'name' FROM tasks").fetchone()[0], "开发任务")

    def test_task_upgrade_idempotent_and_log_fk(self):
        self.legacy(1)
        for _ in range(2):
            initialize_workbench(self.schema)
            with open_store(self.schema) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM t_dev_task_node_run").fetchone()[0], 1)
                with self.assertRaises(psycopg.errors.ForeignKeyViolation):
                    db.execute("""INSERT INTO t_dev_task_node_log(task_id,node_code,attempt_no,event_time,kind,content)
                                  VALUES ('key','product',99,'time','log','无对应轮次')""")

    def test_merge_preserves_task_identity_and_rebinds_audit(self):
        self.legacy(1)
        initialize_workbench(self.schema)
        target = isolated_schema(self)
        # 替换测试命名空间和互斥锁标识，避免接触同库 public。
        script = (SQL_ROOT / 'migrations/20261224_02_merge_workbench.sql').read_text()
        script = script.replace('workbench', self.schema).replace('public', target)
        with psycopg.connect(self.url) as db:
            db.execute(f'CREATE SCHEMA {target}')
            db.execute(f'SET LOCAL search_path TO {target}')
            db.execute((SQL_ROOT / 'maintenance/table_standards.sql').read_text())
            oid = db.execute(f"SELECT '{self.schema}.t_dev_task'::regclass::oid").fetchone()[0]
            with open_store(self.schema):
                with self.assertRaisesRegex(psycopg.errors.RaiseException, '正在使用'), db.transaction():
                    db.execute(script)
            with db.transaction(force_rollback=True):
                db.execute(f'CREATE TABLE {target}.t_dev_task(id int)')
                with self.assertRaisesRegex(psycopg.errors.RaiseException, '拒绝覆盖'), db.transaction():
                    db.execute(script)
            db.execute(script)
            db.execute(script)
            self.assertIsNone(db.execute("SELECT to_regnamespace(%s)", (self.schema,)).fetchone()[0])
            self.assertEqual(db.execute("SELECT tableoid,task_name FROM t_dev_task").fetchone(), (oid, '开发任务'))
            self.assertEqual(db.execute("SELECT count(*) FROM t_dev_task_node_run").fetchone()[0], 1)
            db.execute("SET LOCAL app.actor_id='41'")
            self.assertEqual(db.execute("UPDATE t_dev_task SET revision=revision+1 RETURNING updated_by").fetchone()[0], '41')
        check_workbench(target)
