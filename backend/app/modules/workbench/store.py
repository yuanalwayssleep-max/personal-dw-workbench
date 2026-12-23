"""工作台运行连接与只读结构检查。"""
from contextlib import contextmanager

import psycopg
from psycopg import sql
from psycopg_pool import ConnectionPool

from app.core.database import engine
from app.modules.workbench.task_records import TASK_COLUMNS

MISSING_ANALYSIS = """NOT EXISTS (SELECT FROM t_dev_task_node n
    WHERE n.task_id=t.id AND n.parent_code='analysis')"""
WORKBENCH_SCHEMA = 'public'
SETUP_HINT = '工作台结构未就绪，请执行 app.core.deployment --scope workbench'


def _database_url():
    return engine.url.set(drivername='postgresql').render_as_string(hide_password=False)


def open_read_pool():
    # 读请求可能仍持有业务库的鉴权连接，单独限流，避免在同一个池中等待第二个连接。
    return ConnectionPool(_database_url(), min_size=0, max_size=4, num_workers=1, open=True)


@contextmanager
def execution_reader(pool, schema):
    """一次读操作使用同一份已提交快照，不共享持有执行锁的写连接。"""
    with pool.connection() as db:
        db.execute(sql.SQL('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY; '
                           'SET LOCAL search_path TO {}').format(sql.Identifier(schema)))
        yield db


@contextmanager
def actor_transaction(db, actor):
    """事务内绑定已鉴权的任务发起人，提交和回滚后均不影响下一请求。"""
    with db.transaction():
        db.execute("SELECT set_config('app.actor_id', %s, true)", (str(actor),))
        yield


def locked_connection(schema):
    # 正式库沿用旧锁名，迁移事务与新旧进程互斥。隔离测试按各自 schema 加锁。
    lock_scope = 'workbench' if schema == WORKBENCH_SCHEMA else schema
    db = psycopg.connect(_database_url(), autocommit=True)
    try:
        if not db.execute('SELECT pg_try_advisory_lock(hashtextextended(%s,0))',
                          ('development:' + lock_scope,)).fetchone()[0]:
            raise RuntimeError('已有后端实例正在使用此开发工作台')
        return db
    except BaseException:
        db.close()
        raise


def validate_workbench(db):
    try:
        versions = {v for v, in db.execute('SELECT version FROM t_dev_migration_history')}
        db.execute(f'SELECT {TASK_COLUMNS} FROM t_dev_task LIMIT 0')
        db.execute('SELECT task_id,node_code,parent_code,sort_no,node_name,status,attributes FROM t_dev_task_node LIMIT 0')
        db.execute('SELECT task_id,node_code,attempt_no,status,payload FROM t_dev_task_node_run LIMIT 0')
        db.execute('SELECT id,task_id,node_code,attempt_no,event_time,kind,content FROM t_dev_task_node_log LIMIT 0')
        db.execute('SELECT id,req_id,status,steps_json,diff_content FROM t_dev_flow_run LIMIT 0')
        db.execute('SELECT flow_id,byte_offset,content FROM t_dev_flow_log LIMIT 0')
        db.execute('SELECT id,requirement_id,content FROM t_dev_task_message LIMIT 0')
        db.execute('SELECT id,requirement_id,content FROM t_dev_task_file LIMIT 0')
        ready = db.execute("""SELECT EXISTS (SELECT FROM pg_constraint
            WHERE conrelid='t_dev_task_node_log'::regclass AND conname='fk_execution_log_attempt' AND convalidated)
            AND EXISTS (SELECT FROM pg_index WHERE indexrelid=to_regclass('uk_dev_flow_running')
            AND indrelid='t_dev_flow_run'::regclass AND indisunique AND indisvalid)""").fetchone()[0]
        if (versions - {'sqlite-v1'} != {'task-records-v2'} or not ready or
                db.execute(f'SELECT 1 FROM t_dev_task t WHERE {MISSING_ANALYSIS} LIMIT 1').fetchone()):
            raise RuntimeError(SETUP_HINT)
    except (psycopg.errors.UndefinedTable, psycopg.errors.UndefinedColumn) as exc:
        raise RuntimeError(SETUP_HINT) from exc


def inspect_store(db, schema):
    with db.transaction():
        db.execute('SET TRANSACTION READ ONLY')
        db.execute(sql.SQL('SET search_path TO {}').format(sql.Identifier(schema)))
        validate_workbench(db)


def check_workbench(schema=WORKBENCH_SCHEMA):
    with psycopg.connect(_database_url(), autocommit=True) as db:
        inspect_store(db, schema)


def open_store(schema=WORKBENCH_SCHEMA):
    db = locked_connection(schema)
    try:
        inspect_store(db, schema)
        return db
    except BaseException:
        db.close()
        raise
