"""美国证监会 SEC EDGAR 英文年报（10-K / 20-F）检索与一键入库接口。"""
import json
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
from ..services import sec_edgar
from ..services.task_log import record_log
from ..storage import get_storage
from ..tasks import dispatch

router = APIRouter(prefix="/api/sec", tags=["美股 SEC 英文年报"])


class SecFetchItem(BaseModel):
    cik: str = Field(..., pattern=r"^\d{1,10}$")
    ticker: str = Field(..., min_length=1, max_length=16, pattern=r"^[A-Za-z0-9.\-]+$")
    company_name: str = Field("", max_length=160)
    year: int = Field(..., ge=1990, le=2100)
    form: str = Field("10-K", max_length=16)
    report_date: str = Field("", max_length=32)
    filing_date: str = Field("", max_length=32)
    title: str = Field("", max_length=255)
    sec_url: str = Field("", max_length=512)


class SecFetchRequest(BaseModel):
    items: List[SecFetchItem] = Field(..., min_length=1, max_length=5)


@router.get("/search", summary="模糊检索美股 / 中概股上市公司（支持中文俗称如苹果/英伟达/特斯拉）")
def search_us_stocks(q: str = Query(..., min_length=1, max_length=50), _user: User = Depends(get_current_user)):
    try:
        return sec_edgar.search_us_stocks(q, limit=12)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"SEC EDGAR 检索失败：{e}")


@router.get("/filings", summary="查询美股公司最近年度 10-K / 20-F 英文年报列表")
def list_us_filings(
    cik: str = Query(..., pattern=r"^\d{1,10}$"),
    ticker: str = Query(..., min_length=1, max_length=16),
    company_name: str = Query("", max_length=160),
    limit: int = Query(5, ge=1, le=8),
    _user: User = Depends(get_current_user),
):
    try:
        return sec_edgar.list_us_annual_reports(cik, ticker, company_name=company_name, limit=limit)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"查询 SEC 年报列表失败：{e}")


@router.post("/fetch", response_model=List[ReportBrief], summary="一键抓取 SEC 英文年报并触发解析与 AI 中文研报生成")
def fetch_us_reports(
    req: SecFetchRequest,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    created: List[Report] = []
    storage = get_storage()
    for item in req.items:
        if item.sec_url and not sec_edgar.is_valid_sec_url(item.sec_url):
            raise HTTPException(status_code=400, detail="非法的 SEC EDGAR 报告链接（仅允许 https://www.sec.gov/Archives/edgar/）")
        payload = item.model_dump()
        raw_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        key = f"sec/{datetime.now():%Y%m}/{uuid.uuid4().hex}.json"
        storage.save(key, raw_bytes)
        ticker = item.ticker.upper()
        cname = item.company_name or ticker
        filename = f"{ticker}_{cname}_FY{item.year}_{item.form}.sec"
        report = Report(
            user_id=current_user.id,
            filename=filename[:255],
            storage_key=key,
            file_size=len(raw_bytes),
            company_name=cname[:128],
            full_name=cname[:255],
            stock_code=ticker[:16],
            year=item.year,
            status="pending",
            progress="已接入 SEC EDGAR，等待提取 XBRL 财务数据与 10-K 正文",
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
        record_log(
            db,
            current_user.id,
            "sec_fetch",
            f"{cname} ({ticker} · FY{item.year})",
            status="success",
            report_id=report.id,
            detail=f"来自 SEC EDGAR {item.form} 英文年报",
        )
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
