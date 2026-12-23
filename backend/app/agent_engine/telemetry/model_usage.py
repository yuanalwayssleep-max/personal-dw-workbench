"""在模型专用 HTTP 客户端按单次 send 计数，包含 SDK 内部重试。"""
import asyncio
import json
import re
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from time import monotonic
from uuid import uuid4

import httpx
import httpx2
from openai import DefaultAsyncHttpxClient

from .stage import stage_fields
from .context import begin_capture, current_run, emit

_requests: ContextVar[tuple[str | None, list[str]] | None] = ContextVar("model_request_ids", default=None)


@contextmanager
def capture_request_ids() -> Iterator[list[str]]:
    """仅收集当前执行本次调用的请求编号，包含 SDK 重试，不复制请求或响应。"""
    ids: list[str] = []
    token = _requests.set((current_run(), ids))
    try:
        yield ids
    finally:
        _requests.reset(token)


def _usage(body: bytes) -> dict | None:
    try:
        data = json.loads(body)
    except (ValueError, RecursionError):
        return None
    usage = data.get("usage") if isinstance(data, dict) else None
    if not isinstance(usage, dict):
        return None
    inputs = usage.get("prompt_tokens", usage.get("input_tokens"))
    outputs = usage.get("completion_tokens", usage.get("output_tokens"))
    if not all(type(v) is int and 0 <= v < 2**63 for v in (inputs, outputs)):
        return None
    return dict(input_tokens=inputs, output_tokens=outputs)


class _Call:
    def __init__(self, run_id: str, model: str, request):
        self.body = begin_capture()
        try:
            raw = request.content
            if self.body:
                self.body.add(0, raw)
            limit = self.body.budget.limits.model_log_max_bytes if self.body else 5 * 1024 * 1024
            if len(raw) <= limit:
                payload = json.loads(raw)
                name = payload.get("model")
                if isinstance(name, str) and re.fullmatch(r"[\w.:/@-]{1,128}", name):
                    model = name
                if self.body:
                    self.body.stream = payload.get("stream") is True
        except (httpx.RequestNotRead, httpx2.RequestNotRead):
            if self.body:
                self.body.partial[0] = True
        except (ValueError, AttributeError, RecursionError):
            pass
        self.start = monotonic()
        self.event = dict(request_id=str(uuid4()), run_id=run_id, model_name=model, **stage_fields(),
                          started_at=datetime.now(timezone.utc), finished_at=None, duration_ms=None,
                          input_tokens=None, output_tokens=None, status="running")
        capture = _requests.get()
        if capture is not None and capture[0] == run_id:
            capture[1].append(self.event["request_id"])
        emit(self.event)

    def finish(self, status: str, usage: dict | None = None) -> None:
        if self.event["status"] == "running":
            emit_terminal = dict(status=status, finished_at=datetime.now(timezone.utc),
                                 duration_ms=int((monotonic() - self.start) * 1000))
            self.event.update(emit_terminal, **(usage or {}))
            if self.body and status != "succeeded":
                self.body.partial[1] = True
            emit(self.event, self.body)
            self.body = None


class _UsageStream(httpx2.AsyncByteStream, httpx.AsyncByteStream):
    """透传原始 SSE 字节，仅在结束时结算最后一份完整 usage。"""
    def __init__(self, stream: httpx2.AsyncByteStream | httpx.AsyncByteStream, call: _Call):
        self.stream, self.call = stream, call

    async def __aiter__(self):
        tail, usage = b"", None
        sse = self.call.body is None or self.call.body.stream
        try:
            async for chunk in self.stream:
                if self.call.body:
                    self.call.body.add(1, chunk)
                if not sse:
                    yield chunk
                    continue
                lines = (tail + chunk).split(b"\n")
                tail = lines.pop()[-65536:]
                for line in lines:
                    if line.startswith(b"data:") and b'"usage"' in line:
                        usage = _usage(line[5:]) or usage
                yield chunk
            if tail.startswith(b"data:"):
                usage = _usage(tail[5:]) or usage
            if not sse and self.call.body and not self.call.body.partial[1]:
                usage = _usage(self.call.body.data[1])
            self.call.finish("succeeded", usage)
        except BaseException as exc:
            if self.call.body:
                self.call.body.error = type(exc).__name__
            self.call.finish("cancelled" if isinstance(exc, (asyncio.CancelledError, GeneratorExit)) else "failed")
            raise

    async def aclose(self) -> None:
        self.call.finish("cancelled")
        await self.stream.aclose()


class _ModelRequests:
    def __init__(self, model_name: str | None = None, **kwargs):
        super().__init__(**kwargs)
        self.model_name = model_name or "unknown"

    async def send(self, request, **kwargs):
        run_id = current_run()
        if not run_id or request.method != "POST":
            return await super().send(request, **kwargs)
        if kwargs.get("stream"):
            request.headers["Accept-Encoding"] = "identity"
        call = _Call(run_id, self.model_name, request)
        try:
            response = await super().send(request, **kwargs)
        except BaseException as exc:
            if call.body:
                call.body.error = type(exc).__name__
            call.finish("cancelled" if isinstance(exc, asyncio.CancelledError) else "failed")
            raise
        sse = "text/event-stream" in response.headers.get("content-type", "")
        if call.body:
            call.body.http_status = response.status_code
            call.body.stream |= sse
        if not response.is_stream_consumed and response.is_success and (sse or call.body):
            response.stream = _UsageStream(response.stream, call)
        else:
            try:
                if call.body:
                    call.body.add(1, response.content)
                tokens = _usage(response.content)
            except (httpx.ResponseNotRead, httpx2.ResponseNotRead):
                if call.body:
                    call.body.partial[1] = True
                tokens = None
            call.finish("succeeded" if response.is_success else "failed", tokens)
        return response


class ModelHttpClient(_ModelRequests, DefaultAsyncHttpxClient):
    """保留 OpenAI SDK 的 httpx2 默认连接配置。"""


class CodeModelHttpClient(_ModelRequests, httpx.AsyncClient):
    """保留代码开发 Agent 原生 httpx 的传输层和异常类型。"""
