"""在临时 schema 中验证业务表改名，不读写实际业务记录。"""
from pathlib import Path
from unittest import TestCase
from uuid import uuid4

from sqlalchemy.exc import DBAPIError

from app.core.database import engine

SQL = Path(__file__).resolve().parents[2] / "sql" / "postgresql"


class TableRenameTest(TestCase):
    def test_rename_preserves_data_keys_and_sequence(self):
        with engine.connect() as conn:
            run = conn.exec_driver_sql
            schema = "test_rename_" + uuid4().hex
            run(f"CREATE SCHEMA {schema}")
            run(f"SET LOCAL search_path TO {schema}")
            run("""CREATE TABLE company(id serial PRIMARY KEY, name text);
                   CREATE TABLE workspace_project(id text PRIMARY KEY, company_id int REFERENCES company(id));
                   CREATE TABLE dev_task(id text PRIMARY KEY);
                   CREATE TABLE dev_task_node(task_id text REFERENCES dev_task(id), code text,
                                              PRIMARY KEY(task_id, code));
                   CREATE VIEW project_names AS SELECT p.id,c.name FROM workspace_project p
                       JOIN company c ON c.id=p.company_id;
                   INSERT INTO company(name) VALUES ('旧公司');
                   INSERT INTO workspace_project VALUES ('p1',1);
                   INSERT INTO dev_task VALUES ('t1');
                   INSERT INTO dev_task_node VALUES ('t1','product');""")
            old = run("SELECT 'company'::regclass::oid, 'dev_task_node'::regclass::oid").one()
            for _ in range(2):
                for script in ("migrations/rename_business_tables.sql", "migrations/rename_workbench_tables.sql"):
                    run((SQL / script).read_text())
            self.assertEqual(run("SELECT 't_org_company'::regclass::oid, 't_dev_task_node'::regclass::oid").one(), old)
            self.assertEqual(run("SELECT * FROM project_names").all(), [("p1", "旧公司")])
            self.assertEqual(run("SELECT * FROM t_dev_task_node").all(), [("t1", "product")])
            self.assertEqual(run("INSERT INTO t_org_company(name) VALUES ('新公司') RETURNING id").scalar(), 2)
            self.assertEqual(run("""SELECT count(*) FROM pg_constraint WHERE contype='f' AND convalidated
                                     AND connamespace=current_schema()::regnamespace""").scalar(), 2)

    def test_conflict_rolls_back_earlier_renames(self):
        with engine.connect() as conn:
            run = conn.exec_driver_sql
            schema = "test_conflict_" + uuid4().hex
            run(f"CREATE SCHEMA {schema}")
            run(f"SET LOCAL search_path TO {schema}")
            run("""CREATE TABLE auth_user(id int); CREATE TABLE company(id int);
                   CREATE TABLE t_org_company(id int);
                   INSERT INTO company VALUES (1); INSERT INTO t_org_company VALUES (2)""")
            with self.assertRaisesRegex(DBAPIError, "新旧表名冲突"), conn.begin_nested():
                run((SQL / "migrations/rename_business_tables.sql").read_text())
            self.assertIsNotNone(run("SELECT to_regclass('auth_user')").scalar())
            self.assertIsNone(run("SELECT to_regclass('t_sys_user')").scalar())
            self.assertEqual(run("SELECT * FROM company CROSS JOIN t_org_company").one(), (1, 2))
