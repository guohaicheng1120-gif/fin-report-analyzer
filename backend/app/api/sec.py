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
    cik: str
    ticker: str
    company_name: str = ""
    year: int
    form: str = "10-K"
    report_date: str = ""
    filing_date: str = ""
    title: str = ""
    sec_url: str = ""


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
    cik: str = Query(..., min_length=1, max_length=20),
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
        db.add(report)
        db.commit()
        db.refresh(report)
        record_log(
            db,
            current_user.id,
            "sec_fetch",
            f"{cname} ({ticker} · FY{item.year})",
            status="success",
            report_id=report.id,
            detail=f"来自 SEC EDGAR {item.form} 英文年报",
        )
        dispatch("process_report", report.id, background_tasks)
        created.append(report)
    return created
