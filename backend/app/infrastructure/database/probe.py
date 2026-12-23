"""数据库探活只建立会话，禁止执行用户 SQL 或传递附加参数。"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore
from time import monotonic
from typing import Protocol

class ProbeTarget(Protocol):
    @property
    def dbType(self) -> str: ...

    host: str
    port: int
    databaseName: str | None
    username: str | None

REQUEST_TIMEOUT = 10
MAX_PROBES = 4
_pool = ThreadPoolExecutor(max_workers=MAX_PROBES, thread_name_prefix='database-probe')
_slots = BoundedSemaphore(MAX_PROBES)

def _hive(body: ProbeTarget, password: str):
    # 直接使用 PyHive 的 HiveServer2 协议，避免高层 connect 自动执行 USE。
    from pyhive.hive import get_pure_sasl_client
    from TCLIService import TCLIService, ttypes
    from thrift.protocol.TBinaryProtocol import TBinaryProtocol
    from thrift.transport.TSocket import TSocket
    from thrift_sasl import TSaslClientTransport

    socket = TSocket(body.host, body.port)
    socket.setTimeout(3000)
    user = body.username or 'anonymous'
    transport = TSaslClientTransport(
        lambda: get_pure_sasl_client(body.host, 'PLAIN', username=user, password=password or 'x'),
        'PLAIN', socket)
    client = TCLIService.Client(TBinaryProtocol(transport))
    try:
        transport.open()
        session = client.OpenSession(ttypes.TOpenSessionReq(
            client_protocol=ttypes.TProtocolVersion.HIVE_CLI_SERVICE_PROTOCOL_V6,
            username=user, configuration={'use:database': body.databaseName or 'default'}))
        if session.status.statusCode not in (0, 1) or session.sessionHandle is None:
            raise RuntimeError(session.status.errorMessage or 'OpenSession failed')
        client.CloseSession(ttypes.TCloseSessionReq(sessionHandle=session.sessionHandle))
    finally:
        transport.close()


def _connect(body: ProbeTarget, password: str):
    params = dict(host=body.host, port=body.port, user=body.username, password=password, connect_timeout=3)
    if body.dbType == 'postgre':
        import psycopg
        connection = psycopg.connect(dbname=body.databaseName, **params)
    elif body.dbType == 'mysql':
        import pymysql
        connection = pymysql.connect(database=body.databaseName, read_timeout=3, write_timeout=3, **params)
    elif body.dbType in ('hive', 'spark'):
        return _hive(body, password)
    else:
        return '不支持的数据库类型'
    connection.close()


def _failure(exc):
    if isinstance(exc, ImportError):
        return '数据库驱动不可用，请检查服务端安装'
    state = getattr(exc, 'sqlstate', '') or ''
    reason = str(exc).lower()
    if state.startswith('28') or any(key in reason for key in (
            'authentication', 'access denied', 'login failed', 'sasl', '认证失败')):
        return '认证失败，请检查用户名和密码'
    if 'timeout' in reason or 'timed out' in reason:
        return '连接超时，请检查网络和端口'
    if any(key in reason for key in ('refused', 'unreachable', 'no route', '拒绝连接',
                                     'could not connect', 'could not translate', "can't connect")):
        return '数据库地址不可达，请检查主机和端口'
    if state == '3D000' or 'unknown database' in reason or ('database' in reason and 'does not exist' in reason):
        return '数据库不存在，请检查数据库名'
    return '连接失败，请检查数据库配置和网络'


def probe(body: ProbeTarget, password: str, *, started: float | None = None) -> dict:
    deadline = (monotonic() if started is None else started) + REQUEST_TIMEOUT
    if monotonic() >= deadline:
        return {'success': False, 'message': '连接超时，请稍后重试'}
    # 超时的底层调用完成前保留名额，避免持续超时导致工作线程或任务队列无限增长。
    if not _slots.acquire(blocking=False):
        return {'success': False, 'message': '测试连接繁忙，请稍后重试'}
    try:
        future = _pool.submit(_connect, body, password)
    except RuntimeError:
        _slots.release()
        return {'success': False, 'message': '测试连接服务不可用，请稍后重试'}
    future.add_done_callback(lambda _: _slots.release())
    try:
        failure = future.result(timeout=deadline - monotonic())
    except TimeoutError:
        failure = '连接超时，请检查网络和端口'
    except Exception as exc:
        failure = _failure(exc)
    return {'success': failure is None, 'message': failure or '连接成功'}
