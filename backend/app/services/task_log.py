"""操作与异步解析任务日志记录工具。"""
import logging
from typing import Optional

from sqlalchemy.orm import Session

from ..models import TaskLog

logger = logging.getLogger(__name__)


def record_log(
    db: Session,
    user_id: Optional[int],
    action: str,
    target: str,
    status: str = "success",
    report_id: Optional[int] = None,
    duration_seconds: Optional[float] = None,
    detail: str = "",
) -> None:
    try:
        db.add(
            TaskLog(
                user_id=user_id,
                report_id=report_id,
                action=action[:32],
                target=(target or "—")[:255],
                status=status[:16],
                duration_seconds=round(float(duration_seconds), 2) if duration_seconds is not None else None,
                detail=(detail or "")[:500] or None,
            )
        )
        db.commit()
    except Exception as e:
        logger.warning("写入任务日志失败：%s", e)
        try:
            db.rollback()
        except Exception:
            pass
