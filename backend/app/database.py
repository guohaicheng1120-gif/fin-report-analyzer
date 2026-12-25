import os

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import settings

connect_args = {}
engine_kwargs = {"pool_pre_ping": True}

if settings.database_url.startswith("sqlite"):
    connect_args = {"check_same_thread": False}
    db_path = settings.database_url.replace("sqlite:///", "", 1)
    if db_path and db_path != ":memory:":
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
else:
    engine_kwargs["pool_recycle"] = 3600

engine = create_engine(settings.database_url, connect_args=connect_args, **engine_kwargs)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    from . import models  # noqa: F401  确保模型已注册

    Base.metadata.create_all(bind=engine)
    # 兼容已有数据库平滑升级：为旧版 reports / users 表补加新增列
    insp = inspect(engine)
    cols = {c["name"] for c in insp.get_columns("reports")}
    if "user_id" not in cols:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE reports ADD COLUMN user_id INTEGER NULL"))
            try:
                conn.execute(text("CREATE INDEX ix_reports_user_id ON reports (user_id)"))
            except Exception:
                pass
    if "business_profile" not in cols:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE reports ADD COLUMN business_profile JSON NULL"))
    user_cols = {c["name"] for c in insp.get_columns("users")}
    if "avatar_key" not in user_cols:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE users ADD COLUMN avatar_key VARCHAR(512) NULL"))
