import logging
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, text
from sqlalchemy.orm import Session

from .api import auth, cninfo, companies, reports, sec
from .auth import get_current_user
from .config import settings
from .database import get_db, init_db
from .llm import retriever, service as llm
from .models import Report, TaskLog, User
from .schemas import SystemInfo

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s [%(name)s] %(message)s")
logger = logging.getLogger(__name__)
_START_TIME = time.time()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if settings.jwt_secret in ("finreport-dev-secret-change-in-prod", "change_me_jwt_secret_key") and not settings.database_url.startswith("sqlite"):
        logger.warning("安全警告：当前正在使用默认 JWT_SECRET，生产环境请务必在 .env 中设置高强度随机密钥！")
    init_db()
    # 启动时自动释放因容器滚动部署/重启而被中断的孤儿 processing 任务
    try:
        from .database import SessionLocal
        from .services.pipeline import recover_stale_reports

        db = SessionLocal()
        try:
            recovered = recover_stale_reports(db, stale_minutes=5)
            if recovered:
                logger.warning("启动自愈：已恢复 %d 条因重启中断的解析任务", recovered)
        finally:
            db.close()
    except Exception:
        logger.exception("启动自愈检查失败")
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


@app.middleware("http")
async def request_id_and_timing_middleware(request: Request, call_next):
    """全链路 Request-ID 注入与接口耗时响应头，便于 Nginx -> FastAPI -> 日志排障。"""
    req_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
    request.state.request_id = req_id
    t0 = time.perf_counter()
    response = await call_next(request)
    elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
    response.headers["X-Request-ID"] = req_id
    response.headers["X-Process-Time-Ms"] = str(elapsed_ms)
    return response


app.include_router(auth.router)
app.include_router(cninfo.router)
app.include_router(sec.router)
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


@app.get("/api/system/health-detail", tags=["系统"], summary="云原生组件实时健康与可观测性状态")
def system_health_detail(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    # 1. 数据库探活与延迟
    db_ok, db_ms = True, None
    try:
        t0 = time.perf_counter()
        db.execute(text("SELECT 1"))
        db_ms = round((time.perf_counter() - t0) * 1000, 2)
    except Exception:
        db_ok = False

    # 2. Redis 与 Celery 状态探活
    redis_status = {"enabled": settings.use_celery, "ok": None, "latency_ms": None, "queue_length": None}
    if settings.use_celery:
        rcli = None
        try:
            import redis as redis_lib

            t0 = time.perf_counter()
            rcli = redis_lib.Redis.from_url(settings.redis_url, socket_connect_timeout=1.5, socket_timeout=1.5)
            rcli.ping()
            redis_status["ok"] = True
            redis_status["latency_ms"] = round((time.perf_counter() - t0) * 1000, 2)
            redis_status["queue_length"] = int(rcli.llen("celery") or 0)
        except Exception as e:
            redis_status["ok"] = False
            redis_status["error"] = str(e)[:120]
        finally:
            if rcli is not None:
                try:
                    rcli.close()
                except Exception:
                    pass

    # 3. 当前用户近 24 小时任务统计（聚合查询，避免全量加载 ORM 大字段）
    since = datetime.now() - timedelta(hours=24)
    log_rows = (
        db.query(TaskLog.status, func.count(TaskLog.id))
        .filter(TaskLog.user_id == current_user.id, TaskLog.created_at >= since)
        .group_by(TaskLog.status)
        .all()
    )
    status_counts = {st: int(cnt) for st, cnt in log_rows}
    total_logs_24h = sum(status_counts.values())
    succ = status_counts.get("success", 0)
    fail = status_counts.get("failed", 0)
    total_finished = succ + fail
    success_rate = round(succ / total_finished * 100, 1) if total_finished else 100.0

    rep_count, total_bytes = (
        db.query(func.count(Report.id), func.coalesce(func.sum(Report.file_size), 0))
        .filter(Report.user_id == current_user.id)
        .one()
    )
    rep_count = int(rep_count or 0)
    total_bytes = int(total_bytes or 0)

    return {
        "status": "healthy" if db_ok and (not settings.use_celery or redis_status["ok"] is not False) else "degraded",
        "uptime_seconds": int(time.time() - _START_TIME),
        "database": {"engine": settings.database_url.split(":", 1)[0], "ok": db_ok, "latency_ms": db_ms},
        "queue": redis_status,
        "storage": {
            "backend": settings.storage_backend,
            "user_files_count": rep_count,
            "user_storage_mb": round(total_bytes / 1024 / 1024, 2),
        },
        "ai": {
            "llm_configured": llm.is_configured(),
            "llm_model": settings.llm_model,
            "rag_mode": retriever.current_rag_mode(),
        },
        "tasks_24h": {
            "total": total_logs_24h,
            "success": succ,
            "failed": fail,
            "success_rate": success_rate,
        },
    }
