import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api import auth, cninfo, companies, reports
from .config import settings
from .database import init_db
from .llm import retriever, service as llm
from .schemas import SystemInfo

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s [%(name)s] %(message)s")

@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title=settings.app_name, version="1.0.0", docs_url="/api/docs", openapi_url="/api/openapi.json", lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",")],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(cninfo.router)
app.include_router(reports.router)
app.include_router(companies.router)

# Prometheus 监控指标：/metrics（仅在容器内网供 Prometheus 抓取，Nginx 不对外暴露）
try:
    from prometheus_fastapi_instrumentator import Instrumentator

    Instrumentator(excluded_handlers=["/metrics", "/api/health"]).instrument(app).expose(app, include_in_schema=False)
except ImportError:  # pragma: no cover
    pass


@app.get("/api/health", tags=["系统"])
def health():
    return {"status": "ok"}


@app.get("/api/system/info", response_model=SystemInfo, tags=["系统"])
def system_info():
    return SystemInfo(
        app_name=settings.app_name,
        llm_configured=llm.is_configured(),
        llm_model=settings.llm_model,
        storage_backend=settings.storage_backend,
        task_mode="Celery + Redis" if settings.use_celery else "后台线程",
        database=settings.database_url.split(":", 1)[0],
        rag_mode=retriever.current_rag_mode(),
    )
