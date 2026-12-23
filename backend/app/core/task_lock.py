"""同一业务 schema 内、跨进程的任务互斥。外部操作期间不持有业务事务。"""
from sqlalchemy import func, select
from sqlalchemy.engine import Connection, Engine


def lock_key(kind: str, task_id: int):
    return func.hashtextextended(func.concat(func.current_schema(), f':{kind}:{task_id}'), 0)


def open_lock_session(engine: Engine) -> Connection:
    """调用方负责 close。物理断开同时释放该会话的全部锁，避免锁随连接返回池中。"""
    connection = engine.connect()
    try:
        connection.detach()
        return connection
    except BaseException:
        connection.close()
        raise


def try_task_lock(connection: Connection, kind: str, task_id: int) -> bool:
    """仅在独立的锁会话上使用，提交后保留会话锁，外部操作期间没有空闲事务。"""
    acquired = connection.scalar(select(func.pg_try_advisory_lock(lock_key(kind, task_id))))
    connection.commit()
    return bool(acquired)
