from __future__ import annotations

import sys
from pathlib import Path

# 直接运行 app/main.py 时将 backend 加入导入路径，避免找不到 app 包。
if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

import app.models  # 注册全部 ORM 映射，包括仅供后台任务使用的模型
from app.api import register_api
from app.core.lifespan import lifespan
from app.core.middleware import RequestTraceMiddleware


def create_app() -> FastAPI:
    app = FastAPI(
        title="Personal DW Workbench API",
        version="0.1.0",
        description="MVP backend for the personal data warehouse workbench.",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=r"https?://(localhost|127\.0\.0\.1|10\.238\.8\.51)(:\d+)?$",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )

    app.add_middleware(RequestTraceMiddleware)
    register_api(app)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
