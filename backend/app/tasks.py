"""异步任务：Celery + Redis 消息队列。

- 生产环境（USE_CELERY=true）：API 只负责接收上传并投递任务，由独立的 worker 容器消费，可水平扩展；
- 本地开发（USE_CELERY=false）：退化为 FastAPI 后台线程执行，无需安装 Redis。
"""
from celery import Celery

from .config import settings

celery_app = Celery("finreport", broker=settings.redis_url, backend=settings.redis_url)
celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="Asia/Shanghai",
    task_acks_late=True,  # 任务执行完才确认，worker 异常退出时任务可重新投递
    task_reject_on_worker_lost=True,  # 容器滚动重启/被杀时自动重新入队，避免永久卡死
    worker_prefetch_multiplier=1,  # PDF 解析是 CPU 密集任务，每次只取一个
    task_soft_time_limit=180,
    task_time_limit=240,
    result_expires=3600,
    broker_connection_retry_on_startup=True,
)


@celery_app.task(name="process_report")
def process_report_task(report_id: int) -> None:
    from .services.pipeline import process_report

    process_report(report_id)


@celery_app.task(name="regenerate_analysis")
def regenerate_analysis_task(report_id: int) -> None:
    from .services.pipeline import regenerate_analysis

    regenerate_analysis(report_id)


def dispatch(task_name: str, report_id: int, background_tasks=None) -> None:
    import threading

    from .services import pipeline

    if settings.use_celery:
        {"process_report": process_report_task, "regenerate_analysis": regenerate_analysis_task}[task_name].delay(report_id)
    else:
        func = {"process_report": pipeline.process_report, "regenerate_analysis": pipeline.regenerate_analysis}[task_name]
        if background_tasks is not None:
            background_tasks.add_task(func, report_id)
        else:
            threading.Thread(target=func, args=(report_id,), daemon=True).start()
