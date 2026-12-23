"""跨模块 HTTP 错误转换。各接口按 endpoint 注册自身需要的兼容格式。"""
from collections.abc import Callable

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import BusinessError
from app.core.logging import trace

ValidationHandler = Callable[[list[dict]], JSONResponse]


def validation_list(errors, status=422):
    # FastAPI 默认错误包含 input 和 ctx，可能带出密码或其他原始请求内容。
    detail = [{key: error[key] for key in ('type', 'loc', 'msg')} for error in errors]
    return JSONResponse(status_code=status, content={'detail': detail})


def form_response(fields, message=None):
    exc = BusinessError.validation(fields, message)
    return JSONResponse(status_code=exc.status_code, content={'detail': exc.detail})


def form_fields(errors, *, nested=False):
    fields = {}
    for error in errors:
        field = str(error['loc'][-1])
        if nested:
            # 保留嵌套字段路径，排除未声明的请求键名。
            loc = error['loc'][1:]
            if error['type'] == 'extra_forbidden':
                loc = loc[:-1]
            field = '.'.join(map(str, loc)) or 'body'
        message = error['msg'].removeprefix('Value error, ')
        if error['type'] in ('missing', 'string_too_short'):
            message = '必填项不能为空'
        fields[field] = message
    return fields


async def integrity_error(request: Request, exc: IntegrityError):
    # 并发提交可能同时通过业务校验，最终由 PostgreSQL 约束判断冲突。
    messages = {'23505': '记录已存在，请检查名称、编码或编号', '23503': '关联记录不存在或仍被引用'}
    code = getattr(exc.orig, 'pgcode', None) or getattr(exc.orig, 'sqlstate', None)
    if code not in messages:
        # 未识别的约束保留 500，不让 SQL 与绑定值进入服务器异常日志。
        trace.error('database error_type=IntegrityError')
        return PlainTextResponse('Internal Server Error', status_code=500)
    return JSONResponse(status_code=409, content={'detail': messages[code]})


def install_error_handlers(app: FastAPI, handlers: dict[Callable, ValidationHandler]):
    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        handler = handlers.get(request.scope.get('endpoint'), validation_list)
        return handler(exc.errors())

    @app.exception_handler(Exception)
    async def internal_error(request: Request, exc: Exception):
        # Starlette 的 ServerErrorMiddleware 位于用户中间件外层，沿用默认的 500 正文。
        rid = getattr(request.state, 'request_id', None)
        return PlainTextResponse('Internal Server Error', status_code=500,
                                 headers={'X-Request-ID': rid} if rid else None)

    app.add_exception_handler(IntegrityError, integrity_error)
