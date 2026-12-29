import csv
import io
import json
import time
import urllib.parse
import uuid
from datetime import datetime, timedelta
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Path, Query, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response, StreamingResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, defer, load_only

from ..analysis.business_profile import extract_business_profile
from ..analysis.indicators import build_calc_detail, collect_indicator_pages, compute_altman_z
from ..auth import get_current_user
from ..config import settings
from ..database import SessionLocal, get_db
from ..llm import retriever, service as llm
from ..metrics import RAG_QUERIES
from ..models import ChatMessageRecord, Report, TaskLog, TextChunk, User
from ..parser.utils import currency_yi_unit
from ..schemas import (
    BatchIdsRequest,
    ChatHistoryItem,
    ChatRequest,
    ChatResponse,
    ReanalyzeRequest,
    ReportBrief,
    ReportDetail,
    TaskLogItem,
)
from ..services.excel_export import build_report_xlsx
from ..services.html_export import build_report_html_brief
from ..services.pdf_preview import evict_cache as evict_preview_cache, render_page_preview_lazy
from ..services.pipeline import collect_excerpts, lookup_3y_cagr, recover_stale_reports, split_periods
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
    storage = get_storage()
    await run_in_threadpool(storage.save, key, data)
    report = Report(
        user_id=current_user.id,
        filename=filename[:255],
        storage_key=key,
        file_size=len(data),
        status="pending",
        progress="等待处理",
    )
    try:
        db.add(report)
        await run_in_threadpool(db.commit)
        await run_in_threadpool(db.refresh, report)
    except Exception:
        db.rollback()
        try:
            await run_in_threadpool(storage.delete, key)
        except Exception:
            pass
        raise
    await run_in_threadpool(
        record_log,
        db,
        current_user.id,
        "upload",
        report.filename,
        "success",
        report.id,
        None,
        f"已上传入库 ({round(len(data) / 1024 / 1024, 2)} MB)",
    )
    try:
        await run_in_threadpool(dispatch, "process_report", report.id, background_tasks)
    except Exception as e:
        report.status = "failed"
        report.progress = "任务投递失败"
        report.error = f"消息队列暂不可用：{e}"[:500]
        await run_in_threadpool(db.commit)
        raise HTTPException(status_code=503, detail="异步任务队列暂不可用，请稍后重试")
    return report


@router.get("/logs", response_model=List[TaskLogItem], summary="当前用户操作与解析任务日志")
def list_task_logs(limit: int = 50, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    limit = min(max(limit, 1), 200)
    # 自动修复历史遗留的「排队中」日志：若对应财报已结束则同步为真实终态
    stale_logs = (
        db.query(TaskLog)
        .filter(TaskLog.user_id == current_user.id, TaskLog.status == "queued", TaskLog.report_id.isnot(None))
        .all()
    )
    if stale_logs:
        rids = list({x.report_id for x in stale_logs if x.report_id})
        rep_map = {r.id: r.status for r in db.query(Report.id, Report.status).filter(Report.id.in_(rids)).all()}
        changed = False
        for lg in stale_logs:
            st = rep_map.get(lg.report_id)
            if st == "done" or lg.action in ("cninfo_fetch", "upload"):
                lg.status = "success"
                changed = True
            elif st == "failed" or st is None:
                lg.status = "failed"
                changed = True
        if changed:
            db.commit()
    return (
        db.query(TaskLog)
        .filter(TaskLog.user_id == current_user.id)
        .order_by(TaskLog.id.desc())
        .limit(limit)
        .all()
    )


@router.get("/stats", summary="当前用户财报统计概览")
def report_stats(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = (
        db.query(Report)
        .options(
            load_only(
                Report.id,
                Report.status,
                Report.stock_code,
                Report.parse_seconds,
                Report.total_seconds,
                Report.risks,
            )
        )
        .filter(Report.user_id == current_user.id)
        .all()
    )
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
    recover_stale_reports(db, stale_minutes=6, user_id=current_user.id)
    query = (
        db.query(Report)
        .options(
            defer(Report.financials),
            defer(Report.indicators),
            defer(Report.risks),
            defer(Report.business_profile),
            defer(Report.analysis),
        )
        .filter(Report.user_id == current_user.id)
    )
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
    rows = (
        db.query(Report)
        .options(
            defer(Report.financials),
            defer(Report.indicators),
            defer(Report.risks),
            defer(Report.business_profile),
            defer(Report.analysis),
        )
        .filter(Report.user_id == current_user.id, Report.id.in_(req.ids))
        .all()
    )
    storage = get_storage()
    deleted = 0
    for report in rows:
        try:
            storage.delete(report.storage_key)
        except Exception:
            pass
        db.query(TextChunk).filter(TextChunk.report_id == report.id).delete()
        db.query(ChatMessageRecord).filter(ChatMessageRecord.report_id == report.id).delete()
        db.delete(report)
        retriever.invalidate(report.id)
        evict_preview_cache(report.storage_key)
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
    rows = (
        db.query(Report)
        .options(
            defer(Report.financials),
            defer(Report.indicators),
            defer(Report.risks),
            defer(Report.business_profile),
            defer(Report.analysis),
        )
        .filter(Report.user_id == current_user.id, Report.id.in_(req.ids))
        .all()
    )
    count = 0
    for report in rows:
        stale = report.updated_at and (datetime.now() - report.updated_at) > timedelta(minutes=5)
        if report.status == "processing" and not stale:
            continue
        report.status, report.progress, report.error = "pending", "等待重新解析", None
        db.commit()
        retriever.invalidate(report.id)
        try:
            dispatch("process_report", report.id, background_tasks)
        except Exception as e:
            report.status, report.progress, report.error = "failed", "任务投递失败", f"消息队列暂不可用：{e}"[:500]
            db.commit()
            raise HTTPException(status_code=503, detail="异步任务队列暂不可用，请稍后重试")
        count += 1
    return {"ok": True, "queued": count}


@router.post("/batch-reanalyze", summary="批量重新生成智能分析报告")
def batch_reanalyze_reports(
    req: BatchIdsRequest,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(Report)
        .options(
            defer(Report.financials),
            defer(Report.indicators),
            defer(Report.risks),
            defer(Report.business_profile),
            defer(Report.analysis),
        )
        .filter(Report.user_id == current_user.id, Report.id.in_(req.ids), Report.status == "done")
        .all()
    )
    count = 0
    for report in rows:
        report.status, report.progress = "pending", "等待重新生成分析报告"
        db.commit()
        try:
            dispatch("regenerate_analysis", report.id, background_tasks)
            count += 1
        except Exception:
            report.status, report.progress = "done", "完成"
            db.commit()
    return {"ok": True, "queued": count}


@router.get("/{report_id}", response_model=ReportDetail, summary="财报分析详情")
def get_report(report_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    report = _get_report(db, report_id, current_user.id)
    detail = ReportDetail.model_validate(report)
    # 兼容历史已解析报告：动态补齐三年复合增速、代入实算明细/页码引用、Altman Z'' 注解与报告引用核验
    if detail.financials and detail.indicators:
        items = detail.financials.get("items") or {}
        cur, prev = split_periods(items)
        is_fin = bool(detail.indicators.get("is_financial_company"))
        currency = (detail.financials.get("currency") or "CNY").upper()
        u_yi = currency_yi_unit(currency)

        ind_copy = dict(detail.indicators)
        rows = list(ind_copy.get("items") or [])
        needs_cagr = any(
            isinstance(r, dict) and r.get("key") in ("revenue_cagr_3y", "net_profit_cagr_3y") and r.get("value") is None
            for r in rows
        )
        extra_cagr = lookup_3y_cagr(db, report, items) if needs_cagr else {}
        if extra_cagr:
            cur.update(extra_cagr)

        enriched_rows = []
        for r in rows:
            if not isinstance(r, dict):
                enriched_rows.append(r)
                continue
            rc = dict(r)
            key = rc.get("key")
            if key == "revenue_cagr_3y" and rc.get("value") is None and extra_cagr.get("_revenue_cagr_3y") is not None:
                rc["value"] = round(float(extra_cagr["_revenue_cagr_3y"]), 4)
            elif key == "net_profit_cagr_3y" and rc.get("value") is None and extra_cagr.get("_net_profit_cagr_3y") is not None:
                rc["value"] = round(float(extra_cagr["_net_profit_cagr_3y"]), 4)
            if rc.get("applicable", True) and rc.get("value") is not None and not rc.get("calc_detail"):
                rc["calc_detail"] = build_calc_detail(key, cur, prev, rc["value"], u_yi=u_yi)
            if rc.get("applicable", True) and not rc.get("source_pages"):
                rc["source_pages"] = collect_indicator_pages(key, items)
            enriched_rows.append(rc)
        ind_copy["items"] = enriched_rows

        az = ind_copy.get("altman_z")
        if not az or (az.get("applicable") and "wc_caveat" not in az):
            ind_copy["altman_z"] = compute_altman_z(cur, is_financial=is_fin)
        detail.indicators = ind_copy

    if detail.status == "done" and detail.analysis:
        detail.analysis_verification = llm.verify_analysis_citations(
            detail.analysis,
            (detail.financials or {}).get("items"),
            (detail.indicators or {}).get("items"),
            detail.page_count,
            currency=(detail.financials or {}).get("currency") or "CNY",
        )
    return detail


@router.get("/{report_id}/pdf", summary="查看或下载原始财报 PDF")
def get_report_pdf(report_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    report = _get_report(db, report_id, current_user.id)
    if report.storage_key.startswith("sec/"):
        sec_url = (report.financials or {}).get("sec_url") or ""
        raise HTTPException(
            status_code=400,
            detail=f"该报告来源于 SEC EDGAR 官方在线年报（HTML/XBRL），请直接访问 SEC 官网原文：{sec_url}" if sec_url else "该报告为 SEC 在线年报，无本地 PDF 文件",
        )
    try:
        data = get_storage().load(report.storage_key)
    except Exception:
        raise HTTPException(status_code=404, detail="原始 PDF 文件不存在或已被清理")
    quoted = urllib.parse.quote(report.filename or "report.pdf")
    return Response(
        content=data,
        media_type="application/pdf",
        headers={"Content-Disposition": f"inline; filename*=UTF-8''{quoted}"},
    )


@router.get("/{report_id}/page/{page_no}", summary="渲染指定 PDF 页码的高清图像与高亮文本（原文溯源）")
def get_report_page_preview(
    report_id: int,
    page_no: int = Path(..., ge=1),
    q: str = Query("", max_length=120, description="可选：在页面上荧光高亮的关键词"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    report = _get_report(db, report_id, current_user.id)
    # 美股 SEC 在线 10-K/20-F 报告：直接从已入库的 TextChunk 拼装指定页原文并附带双语扩展关键词与 SEC 官网链接
    if report.storage_key.startswith("sec/"):
        rows = (
            db.query(TextChunk.content)
            .filter(TextChunk.report_id == report_id, TextChunk.page == page_no)
            .order_by(TextChunk.id.asc())
            .all()
        )
        page_text = "\n\n".join(r.content for r in rows).strip()
        kw_list = []
        if q:
            kw_list.append(q.strip())
            for tok in retriever.tokenize(q, expand_synonyms=True):
                if len(tok) >= 2 and tok not in kw_list:
                    kw_list.append(tok)
            kw_list = kw_list[:10]
        low_text = page_text.lower()
        match_cnt = sum(low_text.count(k.lower()) for k in kw_list) if (kw_list and low_text) else 0
        return {
            "page": page_no,
            "page_count": report.page_count or page_no,
            "query": q,
            "keywords": kw_list,
            "match_count": match_cnt,
            "text": page_text or "（该页暂无原文片段，可点击右上角打开 SEC 官网原始年报）",
            "image_data_url": None,
            "is_text_only": True,
            "sec_url": (report.financials or {}).get("sec_url") or "",
        }

    storage_key = report.storage_key
    # 渲染 PDF 页面耗时较长，提前释放 DB 连接池
    db.close()

    def _load_pdf_bytes() -> bytes:
        try:
            return get_storage().load(storage_key)
        except Exception:
            raise HTTPException(status_code=404, detail="原始 PDF 文件不存在，无法渲染预览")

    try:
        return render_page_preview_lazy(storage_key, _load_pdf_bytes, page_no, query=q)
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"PDF 页面渲染失败：{e}")


@router.get("/{report_id}/search", summary="财报全文关键词极速检索（返回匹配页码与高亮上下文摘录）")
def search_report_text(
    report_id: int,
    q: str = Query(..., min_length=1, max_length=100, description="检索关键词"),
    limit: int = Query(20, ge=1, le=50),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    report = _get_report(db, report_id, current_user.id)
    kw = q.strip()
    if not kw:
        return {"query": "", "total": 0, "mode": "exact", "hits": []}
    rows = (
        db.query(TextChunk.page, TextChunk.content)
        .filter(TextChunk.report_id == report_id)
        .order_by(TextChunk.page.asc(), TextChunk.id.asc())
        .all()
    )
    kw_low = kw.lower()
    exact_hits = []
    seen_pages = set()
    for page, content in rows:
        txt = content or ""
        pos = txt.lower().find(kw_low)
        if pos == -1:
            continue
        if page in seen_pages:
            continue
        seen_pages.add(page)
        start = max(0, pos - 60)
        end = min(len(txt), pos + len(kw) + 120)
        snippet = ("…" if start > 0 else "") + txt[start:end].replace("\n", " ") + ("…" if end < len(txt) else "")
        exact_hits.append({
            "page": page,
            "snippet": snippet,
            "count": txt.lower().count(kw_low),
        })
        if len(exact_hits) >= limit:
            break
    if exact_hits:
        return {"query": kw, "total": len(exact_hits), "mode": "exact", "hits": exact_hits}

    # 无精确子串命中时，自动降级为双语 BM25 语义同义词检索（支持中文搜英文年报）
    chunks = [(p, c) for p, c in rows]
    bm_hits = retriever.get_retriever(
        report_id, lambda: chunks, version=str(report.updated_at or "")
    ).search(kw, k=min(limit, 10), use_hybrid=False)
    return {
        "query": kw,
        "total": len(bm_hits),
        "mode": "bilingual_bm25",
        "hits": [
            {
                "page": h["page"],
                "snippet": h["content"][:180].replace("\n", " ") + ("…" if len(h["content"]) > 180 else ""),
                "count": 1,
                "score": h.get("score"),
            }
            for h in bm_hits
        ],
    }


@router.delete("/{report_id}", summary="删除财报")
def delete_report(report_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    report = _get_report(db, report_id, current_user.id)
    storage_key = report.storage_key
    target_label = f"{report.company_name or report.filename} ({report.year or '—'})"
    try:
        get_storage().delete(storage_key)
    except Exception:
        pass
    db.query(TextChunk).filter(TextChunk.report_id == report_id).delete()
    db.query(ChatMessageRecord).filter(ChatMessageRecord.report_id == report_id).delete()
    db.delete(report)
    db.commit()
    record_log(db, current_user.id, "delete", target_label, status="success", detail=f"删除报告 ID: {report_id}")
    retriever.invalidate(report_id)
    evict_preview_cache(storage_key)
    return {"ok": True}


@router.post("/{report_id}/reprocess", response_model=ReportBrief, summary="重新解析财报")
def reprocess_report(
    report_id: int,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    report = _get_report(db, report_id, current_user.id)
    stale = report.updated_at and (datetime.now() - report.updated_at) > timedelta(minutes=5)
    if report.status == "processing" and not stale:
        raise HTTPException(status_code=409, detail="报告正在处理中（如超过 5 分钟无进展可强制重跑）")
    report.status, report.progress, report.error = "pending", "等待重新解析", None
    db.commit()
    retriever.invalidate(report.id)
    try:
        dispatch("process_report", report.id, background_tasks)
    except Exception as e:
        report.status, report.progress, report.error = "failed", "任务投递失败", f"消息队列暂不可用：{e}"[:500]
        db.commit()
        raise HTTPException(status_code=503, detail="异步任务队列暂不可用，请稍后重试")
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
    report.status, report.progress = "pending", "等待重新生成分析报告"
    db.commit()
    try:
        dispatch("regenerate_analysis", report.id, background_tasks)
    except Exception:
        report.status, report.progress = "done", "完成"
        db.commit()
        raise HTTPException(status_code=503, detail="异步任务队列暂不可用，请稍后重试")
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
    meta = {
        "company_name": report.company_name,
        "stock_code": report.stock_code,
        "year": report.year,
        "currency": (report.financials or {}).get("currency", "CNY"),
    }
    profile = extract_business_profile(meta, chunks)
    report.business_profile = profile
    db.commit()
    return profile


@router.post("/{report_id}/reanalyze/stream", summary="流式重新生成智能分析报告（支持多专业视角与防幻觉核验）")
def reanalyze_report_stream(
    report_id: int,
    req: Optional[ReanalyzeRequest] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    report = _get_report(db, report_id, current_user.id)
    if report.status != "done" or not report.financials or not report.indicators:
        raise HTTPException(status_code=409, detail="报告尚未解析完成")

    perspective = (req.perspective if req else "investor")
    rows = db.query(TextChunk.page, TextChunk.content).filter(TextChunk.report_id == report_id).order_by(TextChunk.id).all()
    chunks = [(r.page, r.content) for r in rows]
    excerpts = collect_excerpts(chunks, limit_chars=4000)
    meta = {
        "company_name": report.company_name,
        "stock_code": report.stock_code,
        "year": report.year,
        "currency": (report.financials or {}).get("currency", "CNY"),
    }
    fin_items = (report.financials or {}).get("items") or {}
    ind_items = (report.indicators or {}).get("items") or []
    risks = report.risks or []
    page_count = report.page_count
    user_id = current_user.id
    target_label = f"{report.company_name or report.filename} ({report.year or '—'})"

    def event_gen():
        t0 = time.time()
        ttft = None
        parts: List[str] = []
        p_label = llm.PERSPECTIVES.get(perspective, llm.PERSPECTIVES["investor"])["label"]
        yield f"event: meta\ndata: {json.dumps({'perspective': perspective, 'perspective_label': p_label}, ensure_ascii=False)}\n\n"
        try:
            for chunk in llm.stream_generate_analysis(meta, fin_items, ind_items, risks, excerpts, perspective=perspective):
                if ttft is None:
                    ttft = round(time.time() - t0, 2)
                parts.append(chunk)
                yield f"event: delta\ndata: {json.dumps({'content': chunk}, ensure_ascii=False)}\n\n"

            full_text = "".join(parts).strip()
            elapsed = round(time.time() - t0, 2)
            verification = llm.verify_analysis_citations(
                full_text, fin_items, ind_items, page_count, currency=meta["currency"]
            )

            # 持久化新报告与日志（校验归属与状态，避免流式期间报告被删除或重跑覆盖）
            save_db = SessionLocal()
            try:
                rep = save_db.get(Report, report_id)
                if rep is not None and rep.user_id == user_id and rep.status == "done" and full_text:
                    rep.analysis = full_text
                    save_db.commit()
                record_log(
                    save_db,
                    user_id,
                    "reanalyze",
                    target_label,
                    status="success",
                    report_id=report_id,
                    duration_seconds=elapsed,
                    detail=f"{p_label}，首字 {ttft or elapsed}s，总耗时 {elapsed}s",
                )
            finally:
                save_db.close()

            yield f"event: done\ndata: {json.dumps({'elapsed_seconds': elapsed, 'ttft_seconds': ttft, 'verification': verification}, ensure_ascii=False)}\n\n"
        except Exception as e:
            yield f"event: error\ndata: {json.dumps({'detail': str(e)}, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/{report_id}/chat/history", response_model=List[ChatHistoryItem], summary="获取财报智能问答历史")
def get_chat_history(report_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _get_report(db, report_id, current_user.id)
    return (
        db.query(ChatMessageRecord)
        .filter(ChatMessageRecord.report_id == report_id, ChatMessageRecord.user_id == current_user.id)
        .order_by(ChatMessageRecord.id.asc())
        .limit(100)
        .all()
    )


@router.delete("/{report_id}/chat/history", summary="清空财报智能问答历史")
def clear_chat_history(report_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _get_report(db, report_id, current_user.id)
    db.query(ChatMessageRecord).filter(
        ChatMessageRecord.report_id == report_id, ChatMessageRecord.user_id == current_user.id
    ).delete()
    db.commit()
    return {"ok": True}


@router.post("/{report_id}/chat", response_model=ChatResponse, summary="财报智能问答")
def chat(
    report_id: int,
    req: ChatRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    report = _get_report(db, report_id, current_user.id)
    if report.status != "done" or not report.financials or not report.indicators:
        raise HTTPException(status_code=409, detail="报告尚未解析完成")

    def loader():
        rows = db.query(TextChunk.page, TextChunk.content).filter(TextChunk.report_id == report_id).order_by(TextChunk.id).all()
        return [(r.page, r.content) for r in rows]

    contexts = retriever.get_retriever(report_id, loader, version=str(report.updated_at or "")).search(req.question, k=5)
    mode = contexts[0].get("retrieval_mode", "bm25") if contexts else "bm25"
    RAG_QUERIES.labels(mode=mode).inc()
    meta = {
        "company_name": report.company_name,
        "stock_code": report.stock_code,
        "year": report.year,
        "currency": (report.financials or {}).get("currency", "CNY"),
    }
    summary = llm.build_data_summary(
        meta,
        (report.financials or {}).get("items") or {},
        (report.indicators or {}).get("items") or [],
        report.risks or [],
    )
    try:
        answer = llm.answer_question(summary, contexts, req.question, [h.model_dump() for h in req.history])
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"大模型调用失败：{e}")

    db.add(ChatMessageRecord(report_id=report_id, user_id=current_user.id, role="user", content=req.question))
    db.add(ChatMessageRecord(
        report_id=report_id, user_id=current_user.id, role="assistant", content=answer, sources=contexts, retrieval_mode=mode
    ))
    db.commit()
    return ChatResponse(answer=answer, sources=contexts, retrieval_mode=mode)


@router.post("/{report_id}/chat/stream", summary="财报智能问答（SSE 流式输出）")
def chat_stream(
    report_id: int,
    req: ChatRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    report = _get_report(db, report_id, current_user.id)
    if report.status != "done" or not report.financials or not report.indicators:
        raise HTTPException(status_code=409, detail="报告尚未解析完成")

    def loader():
        rows = db.query(TextChunk.page, TextChunk.content).filter(TextChunk.report_id == report_id).order_by(TextChunk.id).all()
        return [(r.page, r.content) for r in rows]

    contexts = retriever.get_retriever(report_id, loader, version=str(report.updated_at or "")).search(req.question, k=5)
    mode = contexts[0].get("retrieval_mode", "bm25") if contexts else "bm25"
    RAG_QUERIES.labels(mode=mode).inc()
    meta = {
        "company_name": report.company_name,
        "stock_code": report.stock_code,
        "year": report.year,
        "currency": (report.financials or {}).get("currency", "CNY"),
    }
    summary = llm.build_data_summary(
        meta,
        (report.financials or {}).get("items") or {},
        (report.indicators or {}).get("items") or [],
        report.risks or [],
    )
    history = [h.model_dump() for h in req.history]
    user_id = current_user.id

    def event_gen():
        parts: List[str] = []
        yield f"event: sources\ndata: {json.dumps(contexts, ensure_ascii=False)}\n\n"
        try:
            for chunk in llm.stream_answer_question(summary, contexts, req.question, history):
                parts.append(chunk)
                yield f"event: delta\ndata: {json.dumps({'content': chunk}, ensure_ascii=False)}\n\n"
            full_answer = "".join(parts).strip()
            if full_answer:
                save_db = SessionLocal()
                try:
                    if save_db.get(Report, report_id) is not None:
                        save_db.add(ChatMessageRecord(report_id=report_id, user_id=user_id, role="user", content=req.question))
                        save_db.add(ChatMessageRecord(
                            report_id=report_id, user_id=user_id, role="assistant",
                            content=full_answer, sources=contexts, retrieval_mode=mode,
                        ))
                        save_db.commit()
                except IntegrityError:
                    save_db.rollback()
                finally:
                    save_db.close()
            yield f"event: done\ndata: {json.dumps({'retrieval_mode': mode}, ensure_ascii=False)}\n\n"
        except Exception as e:
            yield f"event: error\ndata: {json.dumps({'detail': str(e)}, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _content_disposition(filename: str) -> str:
    safe_name = (filename or "export").replace("/", "_").replace("\\", "_")
    quoted = urllib.parse.quote(safe_name, safe="")
    return f"attachment; filename*=UTF-8''{quoted}"


def _safe_csv_cell(val):
    """防止 CSV 公式注入（CWE-1236）。"""
    if isinstance(val, str) and val and val[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + val
    return val


@router.get("/{report_id}/export/xlsx", summary="导出多 Sheet 格式化 Excel 工作簿 (.xlsx)")
def export_xlsx(report_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    report = _get_report(db, report_id, current_user.id)
    if report.status != "done" or not report.financials:
        raise HTTPException(status_code=409, detail="报告尚未解析完成")
    data = build_report_xlsx(report)
    fname = f"{report.company_name or '财报'}_{report.year or ''}_财务分析研报.xlsx"
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": _content_disposition(fname)},
    )


@router.get("/{report_id}/export/html", summary="导出可打印/Word 兼容单页研究简报 (.html)")
def export_html_brief(report_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    report = _get_report(db, report_id, current_user.id)
    if report.status != "done" or not report.financials:
        raise HTTPException(status_code=409, detail="报告尚未解析完成")
    data = build_report_html_brief(report)
    fname = f"{report.company_name or '财报'}_{report.year or ''}_深度研究简报.html"
    return Response(
        content=data,
        media_type="text/html; charset=utf-8",
        headers={"Content-Disposition": _content_disposition(fname)},
    )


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
    cur_code = ((report.financials or {}).get("currency") or "CNY").upper()
    yi_unit = currency_yi_unit(cur_code)
    for item in (report.financials.get("items") or {}).values():
        cur = round(item["current"] / 1e8, 4) if item.get("current") is not None else ""
        prev = round(item["previous"] / 1e8, 4) if item.get("previous") is not None else ""
        writer.writerow([
            "财务报表",
            st_names.get(item.get("statement"), ""),
            _safe_csv_cell(item.get("name")),
            cur,
            prev,
            _safe_csv_cell(yi_unit),
        ])
    for ind in (report.indicators or {}).get("items", []):
        writer.writerow([
            "财务指标",
            _safe_csv_cell(ind.get("category_name")),
            _safe_csv_cell(ind.get("name")),
            ind.get("value") if ind.get("value") is not None else "",
            ind.get("previous") if ind.get("previous") is not None else "",
            _safe_csv_cell(f"{ind.get('unit', '')} ({ind.get('formula', '')})"),
        ])
    fname = f"{report.company_name or '财报'}_{report.year or ''}_财务数据与指标.csv"
    # UTF-8 with BOM，确保 Windows Excel 直接双击打开不乱码
    return Response(
        content=("\ufeff" + buf.getvalue()).encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": _content_disposition(fname)},
    )
