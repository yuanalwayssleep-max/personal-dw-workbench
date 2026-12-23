"""执行管理 SSE。内存只负责唤醒；每个订阅者按自己的持久化游标读取。"""
import asyncio
import json
from contextlib import contextmanager


class ExecutionSignals:
    def __init__(self):
        self.listeners: dict[str, set[asyncio.Event]] = {}

    @contextmanager
    def subscribe(self, task_id):
        wake = asyncio.Event()
        group = self.listeners.setdefault(task_id, set())
        group.add(wake)
        try:
            yield wake
        finally:
            group.remove(wake)
            if not group:
                self.listeners.pop(task_id, None)

    def notify(self, task_id):
        for wake in self.listeners.get(task_id, ()):
            wake.set()


def frame(payload):
    return 'data: ' + json.dumps(payload, ensure_ascii=False, separators=(',', ':')) + '\n\n'


async def execution_stream(tasks, owner, task_id, node, attempt, cursor, revision):
    # 定期重新走登录鉴权；空闲时只发心跳并核对状态，避免占用数据库事务。
    loop = asyncio.get_running_loop()
    expires = loop.time() + 60
    with tasks.execution_signals.subscribe(task_id) as wake:
        while not tasks.closed:
            wake.clear()
            state = await asyncio.to_thread(tasks.execution_status, owner, task_id)
            if (state['status'] != 'running' or state['revision'] != revision
                    or state['node'] != node or state['attempt'] != attempt
                    or state['lastEventId'] < cursor):
                # 节点切换或结束时完整详情包含最后一批日志和产物。
                yield frame({'type': 'refresh'})
                return
            if loop.time() >= expires:
                yield frame({'type': 'renew'})
                return
            if state['lastEventId'] > cursor:
                page = await asyncio.to_thread(tasks.execution_events, owner, task_id, node, attempt, cursor, 100)
                if not page['items']:
                    yield frame({'type': 'refresh'})
                    return
                cursor = page['nextAfterId']
                yield frame({'type': 'events', **page})
                if page['hasMore']:
                    continue
            else:
                yield ': heartbeat\n\n'
            try:
                await asyncio.wait_for(wake.wait(), timeout=12)
            except asyncio.TimeoutError:
                pass
