import uuid
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..config import settings
from ..database import get_db
from ..llm import retriever, service as llm
from ..models import Report, TextChunk, User
from ..schemas import ChatRequest, ChatResponse, ReportBrief, ReportDetail
from ..storage import get_storage
from ..tasks import dispatch

router = APIRouter(prefix="/api/reports", tags=["财报"])


def _get_report(db: Session, report_id: int, user_id: int) -> Report:
    report = db.query(Report).filter(Report.id == report_id, Report.user_id == user_id).first()
    if report is None:
        raise HTTPException(status_code=404, detail="报告不存在")
    return report


@router.post("", response_model=ReportBrief, summary="上传财报 PDF")
async def upload_report(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    filename = file.filename or "report.pdf"
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="仅支持 PDF 格式的文件")
    max_bytes = settings.max_upload_mb * 1024 * 1024
    data = await file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise HTTPException(status_code=413, detail=f"文件大小不能超过 {settings.max_upload_mb}MB")
    if not data.startswith(b"%PDF"):
        raise HTTPException(status_code=400, detail="文件内容不是有效的 PDF")

    key = f"reports/{datetime.now():%Y%m}/{uuid.uuid4().hex}.pdf"
    get_storage().save(key, data)
    report = Report(
        user_id=current_user.id,
        filename=filename[:255],
        storage_key=key,
        file_size=len(data),
        status="pending",
        progress="等待处理",
    )
    db.add(report)
    db.commit()
    db.refresh(report)
    dispatch("process_report", report.id, background_tasks)
    return report


@router.get("", response_model=List[ReportBrief], summary="财报列表")
def list_reports(
    stock_code: Optional[str] = None,
    status: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(Report).filter(Report.user_id == current_user.id)
    if stock_code:
        q = q.filter(Report.stock_code == stock_code)
    if status:
        q = q.filter(Report.status == status)
    return q.order_by(Report.id.desc()).limit(200).all()


@router.get("/{report_id}", response_model=ReportDetail, summary="财报分析详情")
def get_report(report_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _get_report(db, report_id, current_user.id)


@router.delete("/{report_id}", summary="删除财报")
def delete_report(report_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    report = _get_report(db, report_id, current_user.id)
    try:
        get_storage().delete(report.storage_key)
    except Exception:
        pass
    db.query(TextChunk).filter(TextChunk.report_id == report_id).delete()
    db.delete(report)
    db.commit()
    retriever.invalidate(report_id)
    return {"ok": True}


@router.post("/{report_id}/reprocess", response_model=ReportBrief, summary="重新解析财报")
def reprocess_report(
    report_id: int,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    report = _get_report(db, report_id, current_user.id)
    if report.status == "processing":
        raise HTTPException(status_code=409, detail="报告正在处理中")
    report.status, report.progress = "pending", "等待处理"
    db.commit()
    dispatch("process_report", report.id, background_tasks)
    return report


@router.post("/{report_id}/reanalyze", response_model=ReportBrief, summary="重新生成智能分析报告")
def reanalyze_report(
    report_id: int,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    report = _get_report(db, report_id, current_user.id)
    if report.status != "done":
        raise HTTPException(status_code=409, detail="报告尚未解析完成")
    report.status, report.progress = "processing", "等待重新生成分析报告"
    db.commit()
    dispatch("regenerate_analysis", report.id, background_tasks)
    return report


@router.post("/{report_id}/chat", response_model=ChatResponse, summary="财报智能问答")
def chat(
    report_id: int,
    req: ChatRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    report = _get_report(db, report_id, current_user.id)
    if report.status != "done" or not report.financials:
        raise HTTPException(status_code=409, detail="报告尚未解析完成")

    def loader():
        rows = db.query(TextChunk.page, TextChunk.content).filter(TextChunk.report_id == report_id).order_by(TextChunk.id).all()
        return [(r.page, r.content) for r in rows]

    contexts = retriever.get_retriever(report_id, loader).search(req.question, k=5)
    meta = {"company_name": report.company_name, "stock_code": report.stock_code, "year": report.year}
    summary = llm.build_data_summary(meta, report.financials["items"], report.indicators["items"], report.risks or [])
    try:
        answer = llm.answer_question(summary, contexts, req.question, [h.model_dump() for h in req.history])
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"大模型调用失败：{e}")
    return ChatResponse(answer=answer, sources=contexts)
