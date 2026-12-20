from __future__ import annotations

import sys
from pathlib import Path

# 直接运行 app/main.py 时将 backend 加入导入路径，避免找不到 app 包。
if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError

from app.core.lifespan import lifespan
from app.routers.auth import router as auth_router, require_user
from app.routers import code_repo, company, dashboard, data_qa, environment, incident, knowledge, project, requirement, scheduled_task, search, sql_workspace, warehouse_model


def create_app() -> FastAPI:
    app = FastAPI(
        title="Personal DW Workbench API",
        version="0.1.0",
        description="MVP backend for the personal data warehouse workbench.",
        lifespan=lifespan,
    )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        # 默认 422 会包含原始输入；密码不能在响应中回显。
        errors = [{"type": error["type"], "loc": error["loc"], "msg": error["msg"]} for error in exc.errors()]
        status_code = 400 if request.url.path.startswith('/api/v1/code-repo') else 422
        return JSONResponse(status_code=status_code, content={"detail": errors})

    @app.exception_handler(IntegrityError)
    async def integrity_error(request: Request, exc: IntegrityError) -> JSONResponse:
        # 并发提交可能同时通过业务校验，最终由 PostgreSQL 约束判断冲突。
        code = getattr(exc.orig, "pgcode", None)
        if code == "23505":
            return JSONResponse(status_code=409, content={"detail": "记录已存在，请检查名称、编码或编号"})
        if code == "23503":
            return JSONResponse(status_code=409, content={"detail": "关联记录不存在或仍被引用"})
        raise exc

    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=r"https?://(localhost|127\.0\.0\.1|10\.238\.8\.51)(:\d+)?$",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(auth_router, prefix="/api/v1")
    # 保留需求文档的/api路径，同时提供项目统一的/api/v1入口。
    for prefix in ('/api', '/api/v1'):
        app.include_router(scheduled_task.router, prefix=prefix, dependencies=[Depends(require_user)])
    for module in (company, project, environment, sql_workspace, incident, knowledge,
                   warehouse_model, dashboard, data_qa, search, requirement, code_repo):
        app.include_router(module.router, prefix="/api/v1", dependencies=[Depends(require_user)])

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
