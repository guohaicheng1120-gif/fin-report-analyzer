import os

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine.url import make_url
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import settings

connect_args = {}
engine_kwargs = {"pool_pre_ping": True}
_is_sqlite = settings.database_url.startswith("sqlite")

if _is_sqlite:
    connect_args = {"check_same_thread": False}
    db_path = make_url(settings.database_url).database
    if db_path and db_path != ":memory:":
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
else:
    engine_kwargs.update({
        "pool_size": 5,
        "max_overflow": 5,
        "pool_timeout": 30,
        "pool_recycle": 1800,
    })

engine = create_engine(settings.database_url, connect_args=connect_args, **engine_kwargs)

if _is_sqlite:
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_conn, _conn_record):
        cur = dbapi_conn.cursor()
        try:
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA busy_timeout=15000")
        finally:
            cur.close()

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _safe_add_column(table: str, col_name: str, col_ddl: str, post_sql: str = "") -> None:
    insp = inspect(engine)
    cols = {c["name"] for c in insp.get_columns(table)}
    if col_name in cols:
        return
    try:
        with engine.begin() as conn:
            conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_ddl}"))
            if post_sql:
                try:
                    conn.execute(text(post_sql))
                except Exception:
                    pass
    except Exception as exc:
        msg = str(exc).lower()
        # 多 worker 并发启动升级同一表时忽略“列已存在”错误
        if "duplicate column" not in msg and "1060" not in msg and "already exists" not in msg:
            raise


def init_db():
    from . import models  # noqa: F401  确保模型已注册

    Base.metadata.create_all(bind=engine)
    # 兼容已有数据库平滑升级：为旧版 reports / users 表补加新增列
    _safe_add_column("reports", "user_id", "INTEGER NULL", "CREATE INDEX ix_reports_user_id ON reports (user_id)")
    _safe_add_column("reports", "business_profile", "JSON NULL")
    _safe_add_column("users", "avatar_key", "VARCHAR(512) NULL")
    _safe_add_column("users", "token_version", "INTEGER NOT NULL DEFAULT 0")
