from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

from app.api.router import router
from app.core.config import ensure_token, get_settings
from app.core.constants import APP_VERSION
from app.core.db import SessionLocal, init_db
from app.core.errors import AppError
from app.core.logging import configure_logging, get_logger
from app.core.security import verify_authorization
from app.modules.ingestion.service import recover_interrupted_jobs
from app.repositories.store import ensure_defaults
from app.tasks.scheduler import start_scheduler


@asynccontextmanager
async def lifespan(_app: FastAPI):
    configure_logging()
    ensure_token()
    init_db()
    db = SessionLocal()
    try:
        ensure_defaults(db)
        recover_interrupted_jobs(db)
        db.commit()
    finally:
        db.close()
    scheduler = start_scheduler() if get_settings().scheduler else None
    yield
    if scheduler is not None:
        scheduler.shutdown(wait=False)


def create_app() -> FastAPI:
    app = FastAPI(title="GroupInsight", version=APP_VERSION, lifespan=lifespan, docs_url="/docs", redoc_url=None)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_guard(request: Request, call_next):
        request.state.request_id = uuid.uuid4().hex
        if request.url.path.startswith("/api/"):
            try:
                verify_authorization(request.headers.get("authorization"))
            except AppError as exc:
                return _error(exc.status, exc.code, exc.message, request.state.request_id)
        response = await call_next(request)
        response.headers["X-Request-Id"] = request.state.request_id
        return response

    @app.exception_handler(AppError)
    async def app_error(_request: Request, exc: AppError):
        request_id = getattr(_request.state, "request_id", "")
        return _error(exc.status, exc.code, exc.message, request_id)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request: Request, _exc: RequestValidationError):
        request_id = getattr(_request.state, "request_id", "")
        return _error(422, "validation_error", "请求参数无效", request_id)

    @app.exception_handler(Exception)
    async def unexpected(_request: Request, exc: Exception):
        get_logger().error("unhandled %s", exc.__class__.__name__)
        request_id = getattr(_request.state, "request_id", "")
        return _error(500, "internal_error", "服务内部错误", request_id)

    @app.get("/health")
    def health():
        return {"status": "ok", "version": APP_VERSION}

    app.include_router(router)
    _mount_spa(app)
    return app


def _mount_spa(app: FastAPI) -> None:
    static_dir = get_settings().static_dir
    if static_dir is None or not Path(static_dir).exists():
        return
    root = Path(static_dir).resolve()

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        if full_path.startswith("api/") or full_path in {"health", "docs", "openapi.json"}:
            return JSONResponse(status_code=404, content={"code": "not_found", "message": "不存在", "request_id": ""})
        candidate = (root / full_path).resolve() if full_path else root / "index.html"
        if root not in candidate.parents and candidate != root:
            return JSONResponse(status_code=404, content={"code": "not_found", "message": "不存在", "request_id": ""})
        if candidate.is_file():
            return FileResponse(candidate)
        index = root / "index.html"
        if index.is_file():
            return FileResponse(index)
        return JSONResponse(status_code=404, content={"code": "not_found", "message": "不存在", "request_id": ""})


def _error(status: int, code: str, message: str, request_id: str) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={"code": code, "message": message, "request_id": request_id},
        headers={"X-Request-Id": request_id},
    )


app = create_app()
