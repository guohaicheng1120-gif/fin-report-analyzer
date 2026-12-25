"""全局配置：所有配置项均可通过环境变量或 .env 文件覆盖（12-Factor 原则，便于容器化部署）。"""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "智能财报分析系统"

    # ---------- 数据库 ----------
    # 本地开发默认 SQLite；生产环境示例：mysql+pymysql://user:pwd@mysql:3306/finreport?charset=utf8mb4
    database_url: str = "sqlite:///./data/app.db"

    # ---------- 异步任务队列 ----------
    # False：使用 FastAPI 后台线程执行（本地开发无需 Redis）；True：使用 Celery + Redis
    use_celery: bool = False
    redis_url: str = "redis://localhost:6379/0"

    # ---------- 文件存储 ----------
    storage_backend: str = "local"  # local | s3（阿里云 OSS / 腾讯云 COS / MinIO 均兼容 S3 协议）
    local_storage_dir: str = "./data/uploads"
    s3_endpoint: str = ""  # 例：https://oss-cn-shanghai.aliyuncs.com
    s3_region: str = ""  # 例：oss-cn-shanghai
    s3_bucket: str = ""
    s3_access_key: str = ""
    s3_secret_key: str = ""
    s3_addressing_style: str = "virtual"  # 阿里云 OSS 要求 virtual；MinIO 使用 path

    # ---------- 大语言模型（OpenAI 兼容接口：DeepSeek / 通义千问 / Kimi 等） ----------
    llm_api_key: str = ""
    llm_base_url: str = "https://api.deepseek.com"
    llm_model: str = "deepseek-chat"
    llm_timeout: int = 120
    embedding_model: str = "text-embedding-v3"
    enable_hybrid_rag: bool = True

    # ---------- 用户认证（JWT） ----------
    jwt_secret: str = "finreport-dev-secret-change-in-prod"
    jwt_expire_hours: int = 168  # 7 天

    # ---------- 其他 ----------
    max_upload_mb: int = 50
    cors_origins: str = "*"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
