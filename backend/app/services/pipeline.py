"""财报处理流水线：读取文件 → 解析 PDF → 提取财务数据 → 计算指标 → 风险识别 → 建立检索分块 → 生成智能分析报告。"""
import json
import logging
import os
import random
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Dict, List, Optional

from sqlalchemy.exc import OperationalError

from ..analysis.business_profile import extract_business_profile
from ..analysis.indicators import (
    build_indicator_table,
    compute_altman_z,
    compute_cagr,
    compute_dupont,
    compute_indicators,
    compute_scores,
    detect_financial_company,
)
from ..analysis.risk import detect_risks
from ..database import SessionLocal
from ..llm import retriever, service as llm
from ..metrics import (
    EXTRACTION_COVERAGE,
    LLM_CALLS,
    LLM_DURATION,
    PDF_PARSE_SECONDS,
    PIPELINE_TOTAL_SECONDS,
    REPORTS_PROCESSED,
)
from ..models import Report, TaskLog, TextChunk
from ..parser.financial_extractor import apply_llm_values, extract_financials
from ..parser.items import CORE_KEYS
from ..parser.pdf_reader import parse_document
from ..storage import get_storage
from .task_log import record_log

logger = logging.getLogger(__name__)

ANALYSIS_QUERIES = [
    "主营业务 经营情况 讨论与分析",
    "营业收入 增长 下降 原因",
    "行业 竞争格局 发展趋势",
    "可能面对的风险 风险因素",
]
ANALYSIS_QUERIES_EN = [
    "business overview products services revenue",
    "results of operations net sales gross margin operating income",
    "liquidity capital resources cash flows",
    "risk factors competition macroeconomic",
]


def recover_stale_reports(
    db,
    stale_minutes: int = 6,
    user_id: Optional[int] = None,
    pending_minutes: int = 25,
) -> int:
    """自动修复因服务部署重启或超时而长期卡死在 processing / pending 状态的孤儿任务。"""
    now = datetime.now()
    proc_cutoff = now - timedelta(minutes=stale_minutes)
    q = db.query(Report).filter(Report.status == "processing", Report.updated_at < proc_cutoff)
    if user_id is not None:
        q = q.filter(Report.user_id == user_id)
    stuck = q.all()

    # 同时回收因 Redis 重启/断连而长期滞留 pending 的孤儿任务
    pend_cutoff = now - timedelta(minutes=pending_minutes)
    pq = db.query(Report).filter(Report.status == "pending", Report.updated_at < pend_cutoff)
    if user_id is not None:
        pq = pq.filter(Report.user_id == user_id)
    stuck.extend(pq.all())

    if not stuck:
        return 0
    for r in stuck:
        r.status = "failed"
        r.progress = "任务超时或因服务重启中断"
        r.error = "后台容器重启、队列中断或模型响应超时导致任务中断，请点击「重跑」重新解析。"
        db.query(TaskLog).filter(TaskLog.report_id == r.id, TaskLog.status == "queued").update(
            {"status": "failed", "detail": "任务因服务重启或超时中断，可重新解析"}
        )
    for attempt in range(3):
        try:
            db.commit()
            break
        except OperationalError as e:
            db.rollback()
            if _is_deadlock_error(e) and attempt < 2:
                time.sleep(0.15 * (attempt + 1))
                continue
            return 0
    return len(stuck)


def _sync_queued_logs(db, report_id: int, final_status: str) -> None:
    """报告解析完成或失败后，同步把同一报告遗留的「排队中」前置日志更新为最终状态。"""
    try:
        db.query(TaskLog).filter(TaskLog.report_id == report_id, TaskLog.status == "queued").update(
            {"status": final_status}
        )
        db.commit()
    except Exception:
        db.rollback()


def _is_deadlock_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return any(
        tok in msg
        for tok in ("1213", "1205", "deadlock", "lock wait timeout", "database is locked", "2006", "2013")
    )


def _replace_text_chunks(db, report_id: int, chunks: List[tuple]) -> None:
    """安全替换 text_chunks，避免 MySQL InnoDB 并发执行 DELETE+INSERT 引发 1213 间隙锁死锁。"""
    for attempt in range(5):
        try:
            # 1. 仅在确实存在旧分块时（重跑场景）才按主键删除并独立提交，新报告跳过 DELETE 彻底避免间隙锁
            old_ids = [row[0] for row in db.query(TextChunk.id).filter(TextChunk.report_id == report_id).all()]
            if old_ids:
                for i in range(0, len(old_ids), 200):
                    db.query(TextChunk).filter(TextChunk.id.in_(old_ids[i:i + 200])).delete(synchronize_session=False)
                db.commit()

            # 2. 分批写入新分块并立即提交，缩短锁持有时间
            if chunks:
                objs = [TextChunk(report_id=report_id, page=p, content=c) for p, c in chunks]
                for i in range(0, len(objs), 150):
                    db.bulk_save_objects(objs[i:i + 150])
                db.commit()
            return
        except OperationalError as e:
            db.rollback()
            if _is_deadlock_error(e) and attempt < 4:
                wait = round(0.15 * (attempt + 1) + random.uniform(0.05, 0.25), 2)
                logger.warning("写入 text_chunks 遇到数据库锁冲突（report=%s, attempt=%s），%ss 后重试", report_id, attempt + 1, wait)
                time.sleep(wait)
                continue
            raise


def _set(db, report: Report, **kwargs) -> None:
    for attempt in range(4):
        try:
            for k, v in kwargs.items():
                setattr(report, k, v)
            db.commit()
            return
        except OperationalError as e:
            db.rollback()
            if _is_deadlock_error(e) and attempt < 3:
                time.sleep(0.15 * (attempt + 1) + random.uniform(0.05, 0.2))
                continue
            raise


def split_periods(financials: Dict[str, dict]):
    cur = {k: v.get("current") for k, v in financials.items()}
    prev = {k: v.get("previous") for k, v in financials.items()}
    return cur, prev


def build_indicators(
    financials: Dict[str, dict],
    extra_cur: Optional[dict] = None,
    company_name: Optional[str] = None,
    full_name: Optional[str] = None,
    currency: str = "CNY",
):
    """返回 (指标数据 {"items", "scores", "dupont", "is_financial_company"}, 风险列表)。"""
    cur, prev = split_periods(financials)
    if extra_cur:
        cur.update(extra_cur)
    is_fin = detect_financial_company(company_name, full_name, cur)
    rows = build_indicator_table(cur, prev, is_financial=is_fin, currency=currency, fin_items=financials)
    values = compute_indicators(cur, prev)
    dupont = compute_dupont(cur, prev)
    altman_z = compute_altman_z(cur, is_financial=is_fin)
    return {
        "items": rows,
        "scores": compute_scores(values, is_financial=is_fin),
        "dupont": dupont,
        "altman_z": altman_z,
        "is_financial_company": is_fin,
    }, detect_risks(cur, prev, values, is_financial=is_fin, currency=currency)


def lookup_3y_cagr(db, report: Report, cur_values: Dict[str, dict]) -> dict:
    """若同用户已解析过该公司 3 年前的数据，自动计算营收与净利润三年复合增速(CAGR)。"""
    if not report.stock_code or not report.year:
        return {}
    target_year = report.year - 3
    peers = (
        db.query(Report)
        .filter(
            Report.user_id == report.user_id,
            Report.stock_code == report.stock_code,
            Report.status == "done",
            Report.id != report.id,
        )
        .all()
    )
    base_data = None
    for p in peers:
        items = (p.financials or {}).get("items") or {}
        if p.year == target_year:
            base_data = {k: v.get("current") for k, v in items.items() if isinstance(v, dict)}
            break
        if p.year == target_year + 1 and base_data is None:
            base_data = {k: v.get("previous") for k, v in items.items() if isinstance(v, dict)}
    if not base_data:
        return {}
    cur_rev = (cur_values.get("revenue") or {}).get("current")
    if cur_rev is None:
        cur_rev = (cur_values.get("total_revenue") or {}).get("current")
    base_rev = base_data.get("revenue") if base_data.get("revenue") is not None else base_data.get("total_revenue")
    cur_np = (cur_values.get("net_profit") or {}).get("current")
    base_np = base_data.get("net_profit")
    return {
        "_revenue_cagr_3y": compute_cagr(cur_rev, base_rev, 3),
        "_net_profit_cagr_3y": compute_cagr(cur_np, base_np, 3),
        "_base_rev_3y": base_rev,
        "_base_np_3y": base_np,
        "_base_year_3y": target_year,
    }


def _lookup_3y_cagr(db, report: Report, cur_values: Dict[str, dict]) -> dict:
    return lookup_3y_cagr(db, report, cur_values)


def backfill_peer_3y_cagr(db, report: Report) -> None:
    """当较早年份年报解析完成后，自动为同公司 2~3 年后的已解析年报回填三年复合增速(CAGR)。"""
    if not report.stock_code or not report.year:
        return
    try:
        newer = (
            db.query(Report)
            .filter(
                Report.user_id == report.user_id,
                Report.stock_code == report.stock_code,
                Report.status == "done",
                Report.year.in_([report.year + 2, report.year + 3]),
            )
            .all()
        )
        changed = False
        for nr in newer:
            fin_items = (nr.financials or {}).get("items") or {}
            ind_block = nr.indicators or {}
            rows = ind_block.get("items") or []
            if not fin_items or not rows:
                continue
            needs = any(
                r.get("key") in ("revenue_cagr_3y", "net_profit_cagr_3y") and r.get("value") is None
                for r in rows
            )
            if not needs:
                continue
            extra = lookup_3y_cagr(db, nr, fin_items)
            if not extra:
                continue
            cur_map, prev_map = split_periods(fin_items)
            cur_map.update(extra)
            currency = (nr.financials or {}).get("currency") or "CNY"
            u_yi = {
                "CNY": "亿元", "USD": "亿美元", "HKD": "亿港元", "EUR": "亿欧元",
                "TWD": "亿新台币", "JPY": "亿日元", "GBP": "亿英镑", "DKK": "亿丹麦克朗",
            }.get(currency.upper(), f"亿{currency.upper()}")
            from ..analysis.indicators import build_calc_detail

            new_rows = []
            for r in rows:
                rc = dict(r)
                if rc.get("key") == "revenue_cagr_3y" and rc.get("value") is None and extra.get("_revenue_cagr_3y") is not None:
                    rc["value"] = round(float(extra["_revenue_cagr_3y"]), 4)
                    rc["calc_detail"] = build_calc_detail("revenue_cagr_3y", cur_map, prev_map, rc["value"], u_yi=u_yi)
                elif rc.get("key") == "net_profit_cagr_3y" and rc.get("value") is None and extra.get("_net_profit_cagr_3y") is not None:
                    rc["value"] = round(float(extra["_net_profit_cagr_3y"]), 4)
                    rc["calc_detail"] = build_calc_detail("net_profit_cagr_3y", cur_map, prev_map, rc["value"], u_yi=u_yi)
                new_rows.append(rc)
            nr.indicators = {**ind_block, "items": new_rows}
            changed = True
        if changed:
            db.commit()
    except Exception as e:
        logger.debug("回填同公司三年复合增速忽略异常：%s", e)
        db.rollback()


def _is_english_chunks(chunks: List[tuple]) -> bool:
    sample = "".join(c for _, c in chunks[:8])
    if not sample:
        return False
    ascii_letters = sum(1 for ch in sample if "a" <= ch.lower() <= "z")
    return ascii_letters / max(len(sample), 1) > 0.45


def collect_excerpts(chunks: List[tuple], limit_chars: int = 3200) -> List[dict]:
    r = retriever.Retriever(chunks)
    seen, out, total = set(), [], 0
    queries = ANALYSIS_QUERIES_EN if _is_english_chunks(chunks) else ANALYSIS_QUERIES
    for q in queries:
        # 内部固定关键词检索直接走极速 BM25，避免额外 Embedding 延迟
        for hit in r.search(q, k=3, use_hybrid=False):
            key = (hit["page"], hit["content"][:50])
            if key in seen:
                continue
            seen.add(key)
            out.append(hit)
            total += len(hit["content"])
            if total >= limit_chars:
                return out
    return out


def process_report(report_id: int) -> None:
    db = SessionLocal()
    tmp_path: Optional[str] = None
    try:
        # 原子 CAS 抢占任务：避免并发重跑导致双 worker 同时执行并写重 TextChunk
        claimed = (
            db.query(Report)
            .filter(Report.id == report_id, Report.status.in_(["pending", "failed"]))
            .update(
                {"status": "processing", "progress": "读取文件", "error": None, "updated_at": datetime.now()},
                synchronize_session=False,
            )
        )
        db.commit()
        report = db.get(Report, report_id)
        if report is None:
            logger.error("报告 %s 不存在", report_id)
            return
        if claimed == 0:
            logger.info("报告 %s 当前状态为 %s，跳过重复执行", report_id, report.status)
            return
        t0 = time.time()

        data = get_storage().load(report.storage_key)

        # 分支 A：美国证监会 SEC EDGAR 英文年报（XBRL 官方三大报表 + 10-K/20-F 原文）
        if report.storage_key.startswith("sec/"):
            from . import sec_edgar

            sec_meta = json.loads(data.decode("utf-8"))
            _set(db, report, progress="从 SEC EDGAR 提取官方 XBRL 三大报表与 10-K 原文")
            with ThreadPoolExecutor(max_workers=2) as sec_pool:
                f_xbrl = sec_pool.submit(
                    sec_edgar.extract_xbrl_financials,
                    sec_meta["cik"],
                    sec_meta.get("report_date") or "",
                    int(sec_meta.get("year") or report.year or 2025),
                    sec_meta.get("sec_url") or "",
                )
                f_pages = sec_pool.submit(sec_edgar.fetch_sec_filing_pages, sec_meta.get("sec_url") or "")
                xbrl = f_xbrl.result()
                sec_pages = f_pages.result()

            currency = (xbrl.get("currency") or "USD")[:16]
            resolved_full_name = (
                xbrl["entity_name"][:255] if (xbrl.get("entity_name") and not report.full_name) else report.full_name
            )
            extra_cagr = _lookup_3y_cagr(db, report, xbrl["items"])
            indicators, risks = build_indicators(
                xbrl["items"], extra_cur=extra_cagr, company_name=report.company_name, full_name=resolved_full_name, currency=currency
            )
            financials_payload = {
                "unit": currency,
                "currency": currency,
                "source_type": "sec_xbrl",
                "sec_url": sec_meta.get("sec_url") or "",
                "form": sec_meta.get("form") or "10-K",
                "sections": {},
                "checks": xbrl["checks"],
                "items": xbrl["items"],
            }
            chunks = retriever.chunk_pages(sec_pages) if sec_pages else []
            _replace_text_chunks(db, report.id, chunks)
            retriever.invalidate(report.id)
            parse_seconds = round(time.time() - t0, 2)
            PDF_PARSE_SECONDS.observe(parse_seconds)
            covered_core = sum(1 for k in CORE_KEYS if xbrl["items"][k]["current"] is not None)
            EXTRACTION_COVERAGE.observe(covered_core / len(CORE_KEYS))
            _set(
                db,
                report,
                full_name=resolved_full_name,
                page_count=len(sec_pages) or None,
                financials=financials_payload,
                indicators=indicators,
                risks=risks,
                unit=currency,
                parse_seconds=parse_seconds,
                progress="AI 并发生成中文分析报告与业务画像",
            )

            meta = {
                "company_name": report.company_name,
                "stock_code": report.stock_code,
                "year": report.year,
                "currency": currency,
            }
            excerpts = collect_excerpts(chunks, limit_chars=2800)

            def _run_sec_biz():
                t_llm = time.time()
                try:
                    res = extract_business_profile(meta, chunks)
                    LLM_CALLS.labels(task="business_profile", status="success").inc()
                    LLM_DURATION.labels(task="business_profile").observe(time.time() - t_llm)
                    return res
                except Exception:
                    LLM_CALLS.labels(task="business_profile", status="error").inc()
                    logger.exception("提取美股业务画像失败")
                    return None

            def _run_sec_ana():
                t_llm = time.time()
                try:
                    res = llm.generate_analysis(meta, xbrl["items"], indicators["items"], risks, excerpts)
                    LLM_CALLS.labels(task="analysis", status="success").inc()
                    LLM_DURATION.labels(task="analysis").observe(time.time() - t_llm)
                    return res
                except Exception as e:
                    LLM_CALLS.labels(task="analysis", status="error").inc()
                    logger.exception("生成美股分析报告失败")
                    return llm.template_analysis(
                        meta, indicators["items"], risks, note=f"大模型调用失败（{e}），以下为规则引擎生成的报告。"
                    )

            with ThreadPoolExecutor(max_workers=2) as pool:
                f_biz = pool.submit(_run_sec_biz)
                f_ana = pool.submit(_run_sec_ana)
                biz_profile = f_biz.result()
                analysis = f_ana.result()

            total_sec = round(time.time() - t0, 2)
            PIPELINE_TOTAL_SECONDS.observe(total_sec)
            REPORTS_PROCESSED.labels(status="success").inc()
            _set(db, report, business_profile=biz_profile, analysis=analysis, status="done", progress="完成", total_seconds=total_sec)
            backfill_peer_3y_cagr(db, report)
            _sync_queued_logs(db, report.id, "success")
            record_log(
                db,
                report.user_id,
                "parse",
                f"{report.company_name or report.filename} (FY{report.year or '—'})",
                status="success",
                report_id=report.id,
                duration_seconds=total_sec,
                detail=f"SEC XBRL ({currency})，原文 {len(sec_pages)} 页，数据提取 {parse_seconds}s，含AI总计 {total_sec}s",
            )
            return

        # 分支 B：本地 / 巨潮 PDF 财报（支持中文 A 股及英文 PDF 年报）
        fd, tmp_path = tempfile.mkstemp(suffix=".pdf")
        with os.fdopen(fd, "wb") as f:
            f.write(data)

        _set(db, report, progress="解析 PDF 文本")
        doc = parse_document(tmp_path)
        total_text_chars = sum(len("".join(p.split())) for p in (doc.pages or []))
        if total_text_chars < 150:
            raise ValueError("该 PDF 疑似扫描图片版或加密无文本层（未检测到可提取文字），请上传可选中文字的电子版年报 PDF。")
        _set(
            db,
            report,
            company_name=(doc.company_name or report.company_name or "")[:128] or None,
            full_name=(doc.full_name or report.full_name or "")[:255] or None,
            stock_code=(doc.stock_code or report.stock_code or "")[:16] or None,
            year=doc.year or report.year,
            page_count=doc.page_count,
            progress="提取三大报表数据",
        )

        result = extract_financials(tmp_path, doc.pages)
        missing_core = [k for k in CORE_KEYS if result.values[k]["current"] is None]
        if missing_core and llm.is_configured():
            _set(db, report, progress=f"大模型补充提取 {len(missing_core)} 个缺失科目")
            apply_llm_values(result, llm.extract_missing_items(result.section_texts, missing_core))

        _set(db, report, progress="计算财务指标与风险识别")
        extra_cagr = _lookup_3y_cagr(db, report, result.values)
        indicators, risks = build_indicators(
            result.values, extra_cur=extra_cagr, company_name=report.company_name, full_name=report.full_name, currency=result.currency
        )
        financials_payload = {
            "unit": result.unit,
            "currency": result.currency,
            "sections": result.sections,
            "checks": result.checks,
            "items": result.values,
        }

        chunks = retriever.chunk_pages(doc.pages)
        _replace_text_chunks(db, report.id, chunks)
        retriever.invalidate(report.id)
        parse_seconds = round(time.time() - t0, 2)
        PDF_PARSE_SECONDS.observe(parse_seconds)
        covered_core = sum(1 for k in CORE_KEYS if result.values[k]["current"] is not None)
        EXTRACTION_COVERAGE.observe(covered_core / len(CORE_KEYS))
        _set(db, report, financials=financials_payload, indicators=indicators, risks=risks, unit=(result.unit or "元")[:16],
             parse_seconds=parse_seconds, progress="AI 并发生成分析报告与业务画像")

        meta = {
            "company_name": report.company_name,
            "stock_code": report.stock_code,
            "year": report.year,
            "currency": result.currency,
        }
        excerpts = collect_excerpts(chunks, limit_chars=2800)

        def _run_biz():
            t_llm = time.time()
            try:
                res = extract_business_profile(meta, chunks)
                LLM_CALLS.labels(task="business_profile", status="success").inc()
                LLM_DURATION.labels(task="business_profile").observe(time.time() - t_llm)
                return res
            except Exception:
                LLM_CALLS.labels(task="business_profile", status="error").inc()
                logger.exception("提取业务画像失败")
                return None

        def _run_analysis():
            t_llm = time.time()
            try:
                res = llm.generate_analysis(meta, result.values, indicators["items"], risks, excerpts)
                LLM_CALLS.labels(task="analysis", status="success").inc()
                LLM_DURATION.labels(task="analysis").observe(time.time() - t_llm)
                return res
            except Exception as e:
                LLM_CALLS.labels(task="analysis", status="error").inc()
                logger.exception("生成分析报告失败")
                return llm.template_analysis(
                    meta, indicators["items"], risks, note=f"大模型调用失败（{e}），以下为规则引擎生成的报告。"
                )

        # 业务画像与智能分析报告并发调用大模型，总耗时减半
        with ThreadPoolExecutor(max_workers=2) as pool:
            f_biz = pool.submit(_run_biz)
            f_ana = pool.submit(_run_analysis)
            biz_profile = f_biz.result()
            analysis = f_ana.result()

        total_sec = round(time.time() - t0, 2)
        PIPELINE_TOTAL_SECONDS.observe(total_sec)
        REPORTS_PROCESSED.labels(status="success").inc()
        _set(db, report, business_profile=biz_profile, analysis=analysis, status="done", progress="完成", total_seconds=total_sec)
        backfill_peer_3y_cagr(db, report)
        _sync_queued_logs(db, report.id, "success")
        target_label = f"{report.company_name or report.filename} ({report.year or '—'})"
        record_log(
            db,
            report.user_id,
            "parse",
            target_label,
            status="success",
            report_id=report.id,
            duration_seconds=total_sec,
            detail=f"共 {report.page_count or 0} 页，PDF解析 {parse_seconds}s，含AI总计 {total_sec}s，风险 {len(risks)} 条",
        )
    except Exception as e:
        REPORTS_PROCESSED.labels(status="failed").inc()
        logger.exception("处理报告 %s 失败", report_id)
        db.rollback()
        report = db.get(Report, report_id)
        if report is not None:
            _set(db, report, status="failed", progress="处理失败", error=str(e)[:2000])
            _sync_queued_logs(db, report.id, "failed")
            record_log(
                db,
                report.user_id,
                "parse",
                report.filename,
                status="failed",
                report_id=report.id,
                detail=str(e)[:300],
            )
    finally:
        db.close()
        if tmp_path and os.path.exists(tmp_path):
            os.remove(tmp_path)


def regenerate_analysis(report_id: int) -> None:
    db = SessionLocal()
    try:
        report = db.get(Report, report_id)
        if report is None:
            return
        if not report.financials or not report.indicators:
            _set(db, report, status="failed", progress="重新生成失败", error="缺少财务数据或指标，请先重新解析财报。")
            return
        t0 = time.time()
        _set(db, report, status="processing", progress="重新生成智能分析报告", error=None)
        chunks = [(c.page, c.content) for c in report.chunks]
        currency = ((report.financials or {}).get("currency") or "CNY").upper()
        fin_items = (report.financials or {}).get("items") or {}
        ind_items = (report.indicators or {}).get("items") or []
        meta = {
            "company_name": report.company_name,
            "stock_code": report.stock_code,
            "year": report.year,
            "currency": currency,
        }
        try:
            analysis = llm.generate_analysis(meta, fin_items, ind_items, report.risks or [], collect_excerpts(chunks))
        except Exception as e:
            analysis = llm.template_analysis(
                meta, ind_items, report.risks or [], note=f"大模型调用失败（{e}），以下为规则引擎生成的报告。"
            )
        _set(db, report, analysis=analysis, status="done", progress="完成")
        record_log(
            db,
            report.user_id,
            "reanalyze",
            f"{report.company_name or report.filename} ({report.year or '—'})",
            status="success",
            report_id=report.id,
            duration_seconds=round(time.time() - t0, 2),
            detail="已重新生成智能分析报告",
        )
    except Exception as e:
        logger.exception("重新生成分析报告 %s 失败", report_id)
        db.rollback()
        report = db.get(Report, report_id)
        if report is not None:
            # 若已有旧版分析则恢复 done 状态，否则标记 failed，避免永久卡在 processing
            fallback_status = "done" if report.analysis else "failed"
            _set(db, report, status=fallback_status, progress="完成" if fallback_status == "done" else "生成失败", error=str(e)[:2000])
            record_log(
                db,
                report.user_id,
                "reanalyze",
                f"{report.company_name or report.filename} ({report.year or '—'})",
                status="failed",
                report_id=report.id,
                detail=str(e)[:300],
            )
    finally:
        db.close()
