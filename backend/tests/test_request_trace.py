"""HTTP 与后台任务共用请求编号，日志不包含原始请求及业务正文。"""
import asyncio
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase

from fastapi import BackgroundTasks, Request
from fastapi.responses import StreamingResponse
from httpx import ASGITransport, AsyncClient
from sqlalchemy.exc import IntegrityError

from app.core.logging import log_execution, request_id
from app.main import create_app

LOGGER = 'uvicorn.error.workbench'
SECRET = 'private-marker'


class RequestTraceTest(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.app = create_app()
        self.client = AsyncClient(transport=ASGITransport(app=self.app, raise_app_exceptions=False),
                                  base_url='http://test', headers={'X-Request-ID': SECRET, 'Origin': 'http://localhost'})
        self.addAsyncCleanup(self.client.aclose)

    async def test_concurrent_requests_threads_and_background_tasks(self):
        seen = {}
        gate = asyncio.Barrier(2)

        @self.app.post('/trace/{key}')
        async def endpoint(key: str, request: Request, background: BackgroundTasks):
            await gate.wait()
            seen[key] = [request.state.request_id, request_id.get(), await asyncio.to_thread(request_id.get)]
            background.add_task(lambda: seen[key].append(request_id.get()))
            return {'ok': True}

        keys = [SECRET + '1', SECRET + '2']
        with self.assertLogs(LOGGER, 'INFO') as logs:
            results = await asyncio.gather(*(self.client.post('/trace/' + key, params={'token': SECRET},
                                                            json={'password': SECRET}) for key in keys))
        ids = [response.headers['X-Request-ID'] for response in results]
        self.assertEqual(len(set(ids)), 2)
        for key, rid, response in zip(keys, ids, results):
            self.assertRegex(rid, '^[0-9a-f]{32}$')
            self.assertEqual(seen[key], [rid] * 4)
            self.assertIn('X-Request-ID', response.headers['Access-Control-Expose-Headers'])
        self.assertEqual({r.request_id for r in logs.records}, set(ids))
        self.assertNotIn(SECRET, str(logs.output))
        self.assertIn('route=/trace/{key}', str(logs.output))
        self.assertEqual(request_id.get(), '-')

    async def test_stream_is_forwarded_without_buffering(self):
        first = asyncio.Event()
        release = asyncio.Event()
        messages = []

        @self.app.get('/stream')
        async def streaming():
            async def parts():
                yield b': heartbeat\n\n'
                await release.wait()
                yield b'data: ready\n\n'
            return StreamingResponse(parts(), media_type='text/event-stream')

        async def receive():
            await asyncio.Event().wait()

        async def send(message):
            messages.append(message)
            if message.get('body'):
                first.set()

        scope = dict(type='http', asgi={'version': '3.0', 'spec_version': '2.4'}, method='GET',
                     path='/stream', headers=[], query_string=b'', http_version='1.1', scheme='http')
        job = asyncio.create_task(self.app(scope, receive, send))
        try:
            await asyncio.wait_for(first.wait(), 2)
            self.assertFalse(job.done())
            self.assertEqual(messages[1]['body'], b': heartbeat\n\n')
            self.assertEqual(dict(messages[0]['headers'])[b'x-request-id'].decode(), scope['state']['request_id'])
        finally:
            release.set()
            await job
        self.assertEqual(messages[2]['body'], b'data: ready\n\n')

    async def test_error_headers_and_redaction(self):
        @self.app.get('/error')
        async def error():
            raise RuntimeError(SECRET)

        @self.app.get('/constraint')
        async def constraint():
            raise IntegrityError(SECRET, {'password': SECRET}, SimpleNamespace(pgcode='23514'))

        with self.assertLogs(LOGGER, 'INFO') as logs:
            for path, status in [('/error', 500), ('/constraint', 500), ('/' + SECRET, 404),
                                 ('/api/v1/agent/tasks', 404), ('/health', 200)]:
                response = await self.client.get(path)
                self.assertEqual(response.status_code, status)
                self.assertNotIn(SECRET, response.text)
                self.assertIn(response.headers['X-Request-ID'], logs.output[-1])
                self.assertEqual(request_id.get(), '-')
            log_execution('agent', SECRET, 1, 'code', 'failed')
        self.assertNotIn(SECRET, str(logs.output))
        self.assertIn('task_id=ref-', str(logs.output))
        self.assertIn('error_type=RuntimeError', str(logs.output))
