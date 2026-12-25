import csv
import io
import json
import urllib.parse
import uuid
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response, StreamingResponse
from sqlalchemy.orm import Session

from ..analysis.business_profile import extract_business_profile
from ..auth import get_current_user
from ..config import settings
from ..database import get_db
from ..llm import retriever, service as llm
from ..models import Report, TaskLog, TextChunk, User
from ..schemas import BatchIdsRequest, ChatRequest, ChatResponse, ReportBrief, ReportDetail, TaskLogItem
from ..services.task_log import record_log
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
    record_log(db, current_user.id, "upload", report.filename, status="queued", report_id=report.id,
               detail=f"文件大小 {round(len(data) / 1024 / 1024, 2)} MB")
    dispatch("process_report", report.id, background_tasks)
    return report


@router.get("/logs", response_model=List[TaskLogItem], summary="当前用户操作与解析任务日志")
def list_task_logs(limit: int = 50, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    limit = min(max(limit, 1), 200)
    return (
        db.query(TaskLog)
        .filter(TaskLog.user_id == current_user.id)
        .order_by(TaskLog.id.desc())
        .limit(limit)
        .all()
    )


@router.get("/stats", summary="当前用户财报统计概览")
def report_stats(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.query(Report).filter(Report.user_id == current_user.id).all()
    done = [r for r in rows if r.status == "done"]
    parse_times = [r.parse_seconds for r in done if r.parse_seconds is not None]
    total_times = [r.total_seconds for r in done if r.total_seconds is not None]
    companies = {r.stock_code for r in done if r.stock_code}
    high_risks = sum(
        1 for r in done for risk in (r.risks or []) if isinstance(risk, dict) and risk.get("level") == "high"
    )
    return {
        "total_reports": len(rows),
        "done_reports": len(done),
        "company_count": len(companies),
        "avg_parse_seconds": round(sum(parse_times) / len(parse_times), 2) if parse_times else None,
        "avg_total_seconds": round(sum(total_times) / len(total_times), 2) if total_times else None,
        "high_risk_count": high_risks,
    }


@router.get("", response_model=List[ReportBrief], summary="财报列表")
def list_reports(
    stock_code: Optional[str] = None,
    status: Optional[str] = None,
    q: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(Report).filter(Report.user_id == current_user.id)
    if stock_code:
        query = query.filter(Report.stock_code == stock_code)
    if status:
        query = query.filter(Report.status == status)
    if q and q.strip():
        kw = f"%{q.strip()}%"
        query = query.filter(
            (Report.company_name.like(kw)) | (Report.stock_code.like(kw)) | (Report.filename.like(kw))
        )
    return query.order_by(Report.id.desc()).limit(200).all()


@router.post("/batch-delete", summary="批量删除财报")
def batch_delete_reports(
    req: BatchIdsRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.query(Report).filter(Report.user_id == current_user.id, Report.id.in_(req.ids)).all()
    storage = get_storage()
    deleted = 0
    for report in rows:
        try:
            storage.delete(report.storage_key)
        except Exception:
            pass
        db.query(TextChunk).filter(TextChunk.report_id == report.id).delete()
        db.delete(report)
        retriever.invalidate(report.id)
        deleted += 1
    db.commit()
    if deleted:
        record_log(db, current_user.id, "delete", f"批量删除 {deleted} 份财报", status="success",
                   detail=f"涉及报告 ID: {req.ids[:10]}")
    return {"ok": True, "deleted": deleted}


@router.post("/batch-reprocess", summary="批量重新解析财报")
def batch_reprocess_reports(
    req: BatchIdsRequest,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.query(Report).filter(Report.user_id == current_user.id, Report.id.in_(req.ids)).all()
    count = 0
    for report in rows:
        if report.status == "processing":
            continue
        report.status, report.progress = "pending", "等待处理"
        db.commit()
        dispatch("process_report", report.id, background_tasks)
        count += 1
    return {"ok": True, "queued": count}


@router.post("/batch-reanalyze", summary="批量重新生成智能分析报告")
def batch_reanalyze_reports(
    req: BatchIdsRequest,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.query(Report).filter(Report.user_id == current_user.id, Report.id.in_(req.ids), Report.status == "done").all()
    count = 0
    for report in rows:
        report.status, report.progress = "processing", "等待重新生成分析报告"
        db.commit()
        dispatch("regenerate_analysis", report.id, background_tasks)
        count += 1
    return {"ok": True, "queued": count}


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


@router.post("/{report_id}/business-profile", summary="即时提取或刷新公司业务、主营产品与关联交易方画像")
def refresh_business_profile(
    report_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    report = _get_report(db, report_id, current_user.id)
    if report.status != "done":
        raise HTTPException(status_code=409, detail="报告尚未解析完成")
    rows = db.query(TextChunk.page, TextChunk.content).filter(TextChunk.report_id == report_id).order_by(TextChunk.id).all()
    chunks = [(r.page, r.content) for r in rows]
    meta = {"company_name": report.company_name, "stock_code": report.stock_code, "year": report.year}
    profile = extract_business_profile(meta, chunks)
    report.business_profile = profile
    db.commit()
    return profile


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


@router.post("/{report_id}/chat/stream", summary="财报智能问答（SSE 流式输出）")
def chat_stream(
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
    history = [h.model_dump() for h in req.history]

    def event_gen():
        yield f"event: sources\ndata: {json.dumps(contexts, ensure_ascii=False)}\n\n"
        try:
            for chunk in llm.stream_answer_question(summary, contexts, req.question, history):
                yield f"event: delta\ndata: {json.dumps({'content': chunk}, ensure_ascii=False)}\n\n"
            yield "event: done\ndata: {}\n\n"
        except Exception as e:
            yield f"event: error\ndata: {json.dumps({'detail': str(e)}, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _content_disposition(filename: str) -> str:
    quoted = urllib.parse.quote(filename)
    return f"attachment; filename*=UTF-8''{quoted}"


@router.get("/{report_id}/export/markdown", summary="导出 Markdown 分析报告")
def export_markdown(report_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    report = _get_report(db, report_id, current_user.id)
    if report.status != "done" or not report.analysis:
        raise HTTPException(status_code=409, detail="分析报告尚未生成")
    fname = f"{report.company_name or '财报'}_{report.year or ''}_智能分析报告.md"
    return Response(
        content=report.analysis.encode("utf-8"),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": _content_disposition(fname)},
    )


@router.get("/{report_id}/export/csv", summary="导出财务数据与指标 CSV（Excel 兼容）")
def export_csv(report_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    report = _get_report(db, report_id, current_user.id)
    if report.status != "done" or not report.financials:
        raise HTTPException(status_code=409, detail="报告尚未解析完成")
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["模块", "类别", "项目名称", "本期数值", "上期数值", "单位/说明"])
    st_names = {"balance": "资产负债表", "income": "利润表", "cashflow": "现金流量表"}
    for item in (report.financials.get("items") or {}).values():
        cur = round(item["current"] / 1e8, 4) if item.get("current") is not None else ""
        prev = round(item["previous"] / 1e8, 4) if item.get("previous") is not None else ""
        writer.writerow(["财务报表", st_names.get(item.get("statement"), ""), item.get("name"), cur, prev, "亿元"])
    for ind in (report.indicators or {}).get("items", []):
        writer.writerow([
            "财务指标",
            ind.get("category_name"),
            ind.get("name"),
            ind.get("value") if ind.get("value") is not None else "",
            ind.get("previous") if ind.get("previous") is not None else "",
            f"{ind.get('unit', '')} ({ind.get('formula', '')})",
        ])
    fname = f"{report.company_name or '财报'}_{report.year or ''}_财务数据与指标.csv"
    # UTF-8 with BOM，确保 Windows Excel 直接双击打开不乱码
    return Response(
        content=("\ufeff" + buf.getvalue()).encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": _content_disposition(fname)},
    )
