"""显式部署入口。应用启动只读校验，不导入本模块。"""
import argparse
import asyncio
from getpass import getpass
import os
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from pydantic import ValidationError

from app.core.checkpoint_schema import prepare_checkpoints
from app.core.config import settings
from app.core.database import SessionLocal
from app.core.schema import check_schema, initialize_schema
from app.modules.agent_tasks.store import check_agent_tasks, validate_agent_tasks
from app.modules.auth.service import bootstrap
from app.modules.workbench.store import (
    WORKBENCH_SCHEMA, MISSING_ANALYSIS, check_workbench, locked_connection, validate_workbench,
)
from app.modules.workbench.development_flow import recover
from app.modules.workbench.workspace import now
from app.modules.workbench.task_records import TASK_COLUMNS, read_task, write_task
from app.workflow import transition
from app.workflow.analysis import analysis_steps

SQL_ROOT = Path(__file__).resolve().parents[3] / 'sql/postgresql'
SCOPES = ('business', 'workbench', 'checkpoints', 'agent-tasks')


def initialize_agent_tasks(uri: str):
    with psycopg.connect(uri, row_factory=dict_row, connect_timeout=5) as db:
        if not db.execute("""SELECT pg_try_advisory_xact_lock(
                hashtext(current_schema()), hashtext('agent_tasks')) AS locked""").fetchone()['locked']:
            raise RuntimeError('请先停止任务服务')
        db.execute("SET LOCAL lock_timeout='5s'")
        db.execute((SQL_ROOT / 'schema/create_agent_tasks.sql').read_text())
        db.execute("SET LOCAL app.table_scope='agent-tasks'")
        db.execute((SQL_ROOT / 'maintenance/table_standards.sql').read_text())
        validate_agent_tasks(db)


def initialize_workbench(schema=WORKBENCH_SCHEMA):
    with locked_connection(schema) as db, db.transaction():
        if schema == WORKBENCH_SCHEMA:
            if db.execute("SELECT to_regnamespace('workbench')").fetchone()[0] is not None:
                raise RuntimeError("旧工作台尚未迁移，请先执行 app.core.deployment --scope business")
        else:
            db.execute(sql.SQL('CREATE SCHEMA IF NOT EXISTS {}').format(sql.Identifier(schema)))
        db.execute(sql.SQL('SET LOCAL search_path TO {}').format(sql.Identifier(schema)))
        # tasks、migration_history 等旧名只属于原专用模式，不能在 public 中猜测归属。
        if schema != WORKBENCH_SCHEMA:
            db.execute((SQL_ROOT / 'migrations/rename_workbench_tables.sql').read_text(encoding='utf-8'))
        db.execute((SQL_ROOT / 'schema/create_development_workbench.sql').read_text(encoding='utf-8'))
        db.execute("SET LOCAL app.table_scope='workbench'")
        db.execute((SQL_ROOT / 'maintenance/table_standards.sql').read_text(encoding='utf-8'))
        if not db.execute("SELECT 1 FROM t_dev_migration_history WHERE version='task-records-v2'").fetchone():
            migrate_records(db)
        db.execute((SQL_ROOT / 'migrations/20261224_04_finalize_workbench_records.sql').read_text(encoding='utf-8'))
        migrate_analysis(db)
        validate_workbench(db)


def migrate_analysis(db):
    db.execute("SELECT set_config('app.actor_id','migration',true)")
    for row in db.execute(f"SELECT {TASK_COLUMNS} FROM t_dev_task t WHERE {MISSING_ANALYSIS} FOR UPDATE"):
        task = read_task(db, row)
        if task['status'] == 'running':
            transition.interrupt(task, 'failed', '后端执行中断，请检查记录后重试', now())
        # 旧版摘要不能冒充三个设计文档；仅失效状态，不删除执行历史。
        task['stages'][0]['steps'] = analysis_steps(task['name'])
        for stage in task['stages']:
            stage['status'] = 'pending'
        task.update(current_stage='analysis', current_analysis_step='product', status='pending',
                    analysis_upgrade_notice='需求分析已升级为三个设计阶段，旧记录保留，请补齐设计文档后继续。')
        recover(db, task)
        task['revision'] += 1
        task['updated_at'] = now()
        write_task(db, task)


def migrate_records(db):
    # 事务中逐条拆分、回读并比对。任一旧任务无法还原时，表改名和数据变换一起回滚。
    db.execute("SELECT set_config('app.actor_id','migration',true)")
    for key, owner, body, server, label in db.execute(
            'SELECT id,owner,body,dev_server_id,dev_server_name FROM t_dev_task WHERE task_name IS NULL FOR UPDATE'
    ).fetchall():
        if body.get('id', key) != key or body.get('owner', owner) != owner:
            raise ValueError('旧任务编号或归属不一致')
        task = body | dict(id=key, owner=owner, dev_server_id=server, dev_server_name=label)
        task.setdefault('project_id', None)
        write_task(db, task)
        row = db.execute(f'SELECT {TASK_COLUMNS} FROM t_dev_task WHERE id=%s', (key,)).fetchone()
        if read_task(db, row) != task:
            raise ValueError('旧任务拆分后内容不一致，迁移已回滚')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--check', action='store_true', help='只读校验版本和必要字段')
    mode.add_argument('--bootstrap-admin', action='store_true', help='创建初始管理员，不覆盖已有账号')
    parser.add_argument('--scope', choices=('all', *SCOPES), default='all')
    args = parser.parse_args()
    if args.bootstrap_admin:
        if args.scope != 'all':
            parser.error('管理员初始化不接受存储范围')
        check_schema()
        secret = os.environ.get('BOOTSTRAP_ADMIN_PASSWORD') or getpass('初始管理员密码（8-20位，含字母和数字）：')
        try:
            with SessionLocal() as db:
                created = bootstrap(db, secret)
        except ValidationError:
            parser.error('初始密码需为 8-20 位，包含字母和数字')
        print('管理员已创建' if created else '管理员已存在，未修改密码或状态')
        return
    scopes = SCOPES if args.scope == 'all' else (args.scope,)
    for scope in scopes:
        if scope == 'business':
            applied = check_schema() if args.check else initialize_schema()
            print('database_checked' if args.check else 'database_initialized', *(applied or ()))
        elif scope == 'workbench':
            if args.check:
                check_workbench()
            else:
                initialize_workbench()
        elif scope == 'checkpoints':
            asyncio.run(prepare_checkpoints(settings.psycopg_database_url.get_secret_value(), check=args.check))
        else:
            uri = settings.psycopg_database_url.get_secret_value()
            if args.check:
                check_agent_tasks(uri)
            else:
                initialize_agent_tasks(uri)
        if scope != 'business':
            print(scope, 'checked' if args.check else 'initialized')


if __name__ == '__main__':
    main()
