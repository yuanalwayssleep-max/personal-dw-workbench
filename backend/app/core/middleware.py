"""原生 ASGI 中间件，透传流式消息，直到后台任务退出才释放请求上下文。"""
from time import monotonic
from uuid import uuid4

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.logging import request_id, trace


class RequestTraceMiddleware:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)

        rid = uuid4().hex
        scope.setdefault('state', {})['request_id'] = rid
        token = request_id.set(rid)
        started = monotonic()
        status = None
        sent = False

        def record(outcome):
            # 未匹配的路径、路径参数和查询串可能包含敏感值。仅输出静态模板。
            route = getattr(scope.get('route'), 'path', '<unmatched>')
            trace.info('http method=%s route=%s status=%s duration_ms=%.1f outcome=%s',
                       scope['method'], route, status or '-', (monotonic() - started) * 1000, outcome)

        async def send_response(message: Message):
            nonlocal status, sent
            if message['type'] == 'http.response.start':
                status = message['status']
                MutableHeaders(scope=message)['X-Request-ID'] = rid
            await send(message)
            if message['type'] == 'http.response.body' and not message.get('more_body', False):
                sent = True
                record('sent')

        try:
            await self.app(scope, receive, send_response)
        except Exception as exc:
            # 流已开始时不发送第二个响应。保留异常传播，日志中只取异常类型。
            if status is None:
                status = 500
            record('background_error' if sent else 'error')
            trace.error('http error_type=%s', type(exc).__name__)
            raise
        finally:
            request_id.reset(token)
