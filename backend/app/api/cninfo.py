"""巨潮资讯网年报自动检索与抓取接口。"""
import uuid
from datetime import datetime
from typing import List

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..database import get_db
from ..models import Report, User
from ..schemas import ReportBrief
from ..services import cninfo
from ..services.task_log import record_log
from ..storage import get_storage
from ..tasks import dispatch

router = APIRouter(prefix="/api/cninfo", tags=["巨潮资讯自动获取"])


class FetchItem(BaseModel):
    code: str = Field(..., min_length=1, max_length=16)
    company_name: str = Field("", max_length=128)
    year: int = Field(..., ge=1990, le=2100)
    title: str = Field(..., max_length=255)
    adjunct_url: str = Field(..., max_length=512)


class FetchRequest(BaseModel):
    items: List[FetchItem] = Field(..., min_length=1, max_length=6)


@router.get("/search", summary="检索 A 股上市公司")
def search_stocks(q: str = Query(..., min_length=1, max_length=40), _user: User = Depends(get_current_user)):
    try:
        return cninfo.search_stocks(q)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"巨潮资讯网检索失败：{e}")


@router.get("/announcements", summary="查询上市公司最近年度报告列表")
def list_announcements(
    code: str = Query(..., min_length=6, max_length=6),
    org_id: str = Query(..., min_length=1),
    limit: int = Query(5, ge=1, le=8),
    _user: User = Depends(get_current_user),
):
    try:
        return cninfo.list_annual_reports(code, org_id, limit=limit)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"获取年报公告列表失败：{e}")


@router.post("/fetch", response_model=List[ReportBrief], summary="一键从巨潮资讯抓取年报并触发解析")
def fetch_reports(
    req: FetchRequest,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    created: List[Report] = []
    storage = get_storage()
    for item in req.items:
        try:
            data = cninfo.download_pdf(item.adjunct_url)
        except Exception as e:
            raise HTTPException(status_code=502, detail=f"下载 {item.title} 失败：{e}")
        key = f"reports/{datetime.now():%Y%m}/{uuid.uuid4().hex}.pdf"
        storage.save(key, data)
        filename = f"{item.code}_{item.company_name or ''}_{item.year}年年度报告.pdf"
        report = Report(
            user_id=current_user.id,
            filename=filename[:255],
            storage_key=key,
            file_size=len(data),
            company_name=(item.company_name or "")[:128] or None,
            stock_code=item.code[:16],
            year=item.year,
            status="pending",
            progress="已从巨潮资讯网获取，等待解析",
        )
        try:
            db.add(report)
            db.commit()
            db.refresh(report)
        except Exception:
            db.rollback()
            try:
                storage.delete(key)
            except Exception:
                pass
            raise
        record_log(db, current_user.id, "cninfo_fetch", f"{item.company_name or item.code} ({item.year})",
                   status="success", report_id=report.id, detail=f"已从巨潮下载入库 ({round(len(data) / 1024 / 1024, 2)} MB)")
        try:
            dispatch("process_report", report.id, background_tasks)
        except Exception as e:
            report.status = "failed"
            report.progress = "任务投递失败"
            report.error = f"消息队列暂不可用：{e}"[:500]
            db.commit()
            raise HTTPException(status_code=503, detail="异步任务队列暂不可用，请稍后重试")
        created.append(report)
    return created
