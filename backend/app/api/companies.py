"""多年度趋势分析：汇总同一公司（股票代码）的多份年报，逐年计算财务指标。"""
import json
import urllib.parse
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response, StreamingResponse
from sqlalchemy.orm import Session, defer

from ..analysis.indicators import INDICATORS, compute_cagr, compute_indicators
from ..analysis.sustainability import evaluate_sustainability
from ..analysis.valuation import compute_valuation
from ..auth import get_current_user
from ..database import get_db
from ..llm import retriever, service as llm
from ..metrics import RAG_QUERIES
from ..models import Report, TextChunk, User
from ..parser.items import ITEM_BY_KEY
from ..parser.utils import currency_yi_unit
from ..schemas import CompanyBrief, CompareChatRequest
from ..services.excel_export import build_compare_xlsx

router = APIRouter(prefix="/api/companies", tags=["公司趋势"])

TREND_ITEMS = [
    "revenue", "net_profit", "parent_net_profit", "operating_cash_flow",
    "total_assets", "total_liabilities", "total_equity",
]


@router.get("", response_model=List[CompanyBrief], summary="已分析的公司列表")
def list_companies(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = (
        db.query(Report.stock_code, Report.company_name, Report.year)
        .filter(Report.user_id == current_user.id, Report.status == "done", Report.stock_code.isnot(None))
        .order_by(Report.year)
        .all()
    )
    groups: Dict[str, CompanyBrief] = {}
    for code, cname, yr in rows:
        g = groups.get(code)
        if g is None:
            g = groups[code] = CompanyBrief(stock_code=code, company_name=cname, years=[], report_count=0)
        if yr and yr not in g.years:
            g.years.append(yr)
        g.report_count += 1
        g.company_name = cname or g.company_name
    return list(groups.values())


def merge_yearly_values(reports: List[Report]) -> Dict[int, Dict[str, Optional[float]]]:
    """每份年报含本期与上期两列数据：优先采用当年年报的“本期数”，缺失时用下一年年报的“上期数”补充。"""
    primary: Dict[int, Dict[str, Optional[float]]] = {}
    fallback: Dict[int, Dict[str, Optional[float]]] = {}
    for r in reports:
        if not r.year or not r.financials:
            continue
        items = r.financials.get("items", {})
        primary[r.year] = {k: v.get("current") for k, v in items.items()}
        prev = fallback.setdefault(r.year - 1, {})
        for k, v in items.items():
            if prev.get(k) is None and v.get("previous") is not None:
                prev[k] = v["previous"]
    merged: Dict[int, Dict[str, Optional[float]]] = {}
    for year in set(primary) | set(fallback):
        values = dict(fallback.get(year, {}))
        for k, v in primary.get(year, {}).items():
            if v is not None:
                values[k] = v
        merged[year] = values
    return merged


@router.get("/dashboard", summary="总览仪表盘与全屏大屏聚合数据")
def company_dashboard(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    reports = (
        db.query(Report)
        .options(defer(Report.analysis), defer(Report.business_profile))
        .filter(Report.user_id == current_user.id, Report.status == "done")
        .order_by(Report.year, Report.id)
        .all()
    )
    # 按公司保留最新年度的一份已完成报告
    latest_by_company: Dict[str, Report] = {}
    for r in reports:
        key = r.stock_code or r.company_name or str(r.id)
        prev = latest_by_company.get(key)
        if prev is None or (r.year or 0) > (prev.year or 0) or ((r.year or 0) == (prev.year or 0) and r.id > prev.id):
            latest_by_company[key] = r

    company_cards = []
    roes, net_margins, gross_margins, debt_ratios = [], [], [], []
    parse_times = [r.parse_seconds for r in reports if r.parse_seconds is not None]
    total_times = [r.total_seconds for r in reports if r.total_seconds is not None]
    total_risks = sum(len(r.risks or []) for r in reports)
    high_risks = sum(1 for r in reports for x in (r.risks or []) if isinstance(x, dict) and x.get("level") == "high")

    for r in latest_by_company.values():
        fin = (r.financials or {}).get("items", {})
        ind_list = (r.indicators or {}).get("items", [])
        ind_map = {x["key"]: x.get("value") for x in ind_list}
        roe = ind_map.get("roe")
        nm = ind_map.get("net_margin")
        gm = ind_map.get("gross_margin")
        dr = ind_map.get("debt_ratio")
        ctp = ind_map.get("cash_to_profit")
        rev_g = ind_map.get("revenue_growth")
        np_g = ind_map.get("net_profit_growth")
        cr = ind_map.get("current_ratio")
        ic = ind_map.get("interest_coverage")
        if roe is not None:
            roes.append(roe)
        if nm is not None:
            net_margins.append(nm)
        if gm is not None:
            gross_margins.append(gm)
        if dr is not None:
            debt_ratios.append(dr)
        rev_cur = (fin.get("revenue") or {}).get("current")
        rev = rev_cur if rev_cur is not None else (fin.get("total_revenue") or {}).get("current")
        np_ = (fin.get("net_profit") or {}).get("current")
        ocf = (fin.get("operating_cash_flow") or {}).get("current")
        altman = (r.indicators or {}).get("altman_z") or {}
        risk_list = r.risks or []
        high_r_cnt = sum(1 for x in risk_list if isinstance(x, dict) and x.get("level") == "high")
        company_cards.append({
            "report_id": r.id,
            "stock_code": r.stock_code or "—",
            "company_name": r.company_name or r.filename,
            "year": r.year,
            "currency": ((r.financials or {}).get("currency") or "CNY").upper(),
            "is_financial_company": bool((r.indicators or {}).get("is_financial_company")),
            "revenue_yi": round(rev / 1e8, 2) if rev is not None else None,
            "net_profit_yi": round(np_ / 1e8, 2) if np_ is not None else None,
            "ocf_yi": round(ocf / 1e8, 2) if ocf is not None else None,
            "roe": round(roe, 2) if roe is not None else None,
            "net_margin": round(nm, 2) if nm is not None else None,
            "gross_margin": round(gm, 2) if gm is not None else None,
            "debt_ratio": round(dr, 2) if dr is not None else None,
            "cash_to_profit": round(ctp, 2) if ctp is not None else None,
            "revenue_growth": round(rev_g, 2) if rev_g is not None else None,
            "net_profit_growth": round(np_g, 2) if np_g is not None else None,
            "current_ratio": round(cr, 2) if cr is not None else None,
            "interest_coverage": round(ic, 2) if ic is not None else None,
            "altman_z_score": altman.get("score") if altman.get("applicable") else None,
            "altman_z_level": altman.get("level") if altman.get("applicable") else None,
            "scores": (r.indicators or {}).get("scores", {}),
            "dupont": (r.indicators or {}).get("dupont"),
            "risk_count": len(risk_list),
            "high_risk_count": high_r_cnt,
            "risk_titles": [x.get("title") for x in risk_list[:3] if isinstance(x, dict) and x.get("title")],
        })

    def _avg(vals):
        return round(sum(vals) / len(vals), 2) if vals else None

    roe_ranking = sorted([c for c in company_cards if c["roe"] is not None], key=lambda x: x["roe"], reverse=True)[:10]
    revenue_ranking = sorted(
        [c for c in company_cards if c["revenue_yi"] is not None], key=lambda x: x["revenue_yi"], reverse=True
    )[:10]
    net_margin_ranking = sorted(
        [c for c in company_cards if c["net_margin"] is not None], key=lambda x: x["net_margin"], reverse=True
    )[:10]

    return {
        "summary": {
            "company_count": len(company_cards),
            "report_count": len(reports),
            "avg_roe": _avg(roes),
            "avg_net_margin": _avg(net_margins),
            "avg_gross_margin": _avg(gross_margins),
            "avg_debt_ratio": _avg(debt_ratios),
            "avg_parse_seconds": _avg(parse_times),
            "avg_total_seconds": _avg(total_times),
            "total_risks": total_risks,
            "high_risks": high_risks,
        },
        "roe_ranking": [{"name": c["company_name"], "code": c["stock_code"], "value": c["roe"]} for c in roe_ranking],
        "revenue_ranking": [
            {
                "name": c["company_name"],
                "code": c["stock_code"],
                "currency": c["currency"],
                "revenue_yi": c["revenue_yi"],
                "net_profit_yi": c["net_profit_yi"],
            }
            for c in revenue_ranking
        ],
        "net_margin_ranking": [{"name": c["company_name"], "code": c["stock_code"], "value": c["net_margin"]} for c in net_margin_ranking],
        "companies": sorted(company_cards, key=lambda x: x["revenue_yi"] or 0, reverse=True),
    }


@router.get("/compare", summary="多公司/多报告横向对比")
def compare_reports(
    report_ids: str = Query(..., description="逗号分隔的报告 ID，例如 1,2,3"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        ids = list(dict.fromkeys(int(x.strip()) for x in report_ids.split(",") if x.strip()))
    except ValueError:
        raise HTTPException(status_code=400, detail="report_ids 必须为逗号分隔的数字")
    if len(ids) < 2 or len(ids) > 5:
        raise HTTPException(status_code=400, detail="请选择 2~5 份不同的已完成财报进行横向对比")

    reports = (
        db.query(Report)
        .options(defer(Report.analysis), defer(Report.business_profile))
        .filter(Report.user_id == current_user.id, Report.id.in_(ids), Report.status == "done")
        .all()
    )
    by_id = {r.id: r for r in reports}
    ordered = [by_id[i] for i in ids if i in by_id]
    if len(ordered) < 2:
        raise HTTPException(status_code=404, detail="未找到足够的已完成财报")

    compare_keys = [
        "gross_margin", "net_margin", "expense_ratio", "roe", "roa",
        "debt_ratio", "current_ratio", "interest_coverage",
        "revenue_growth", "net_profit_growth", "cash_to_profit", "free_cash_flow",
    ]
    series = []
    for r in ordered:
        fin = (r.financials or {}).get("items", {})
        ind_block = r.indicators or {}
        ind_map = {x["key"]: x for x in ind_block.get("items", [])}
        ind_vals = {k: ind_map.get(k, {}).get("value") for k in compare_keys}
        # 保留 period_expense_ratio 兼容别名，指向真实指标 expense_ratio
        ind_vals["period_expense_ratio"] = ind_vals.get("expense_ratio")
        series.append({
            "report_id": r.id,
            "label": f"{r.company_name or r.filename} ({r.year or '—'})",
            "company_name": r.company_name or r.filename,
            "stock_code": r.stock_code,
            "year": r.year,
            "currency": ((r.financials or {}).get("currency") or "CNY").upper(),
            "is_financial_company": bool(ind_block.get("is_financial_company")),
            "scores": ind_block.get("scores", {}),
            "dupont": (ind_block.get("dupont") or {}).get("current") or {},
            "financials": {
                k: (
                    (fin.get("revenue") or {}).get("current")
                    if k == "revenue" and (fin.get("revenue") or {}).get("current") is not None
                    else (fin.get("total_revenue") or {}).get("current")
                    if k == "revenue"
                    else (fin.get(k) or {}).get("current")
                )
                for k in ["revenue", "net_profit", "operating_cash_flow", "total_assets", "total_equity"]
            },
            "indicators": ind_vals,
            "risk_count": len(r.risks or []),
        })
    return {"items": series}


@router.get("/compare/export/xlsx", summary="导出多公司横向对比 Excel 工作簿 (.xlsx)")
def export_compare_xlsx(
    report_ids: str = Query(..., description="逗号分隔的报告 ID，例如 1,2,3"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        ids = list(dict.fromkeys(int(x.strip()) for x in report_ids.split(",") if x.strip()))
    except ValueError:
        raise HTTPException(status_code=400, detail="report_ids 必须为逗号分隔的数字")
    if len(ids) < 2 or len(ids) > 5:
        raise HTTPException(status_code=400, detail="请选择 2~5 份不同的已完成财报进行导出")
    reports = (
        db.query(Report)
        .options(defer(Report.analysis), defer(Report.business_profile))
        .filter(Report.user_id == current_user.id, Report.id.in_(ids), Report.status == "done")
        .all()
    )
    by_id = {r.id: r for r in reports}
    ordered = [by_id[i] for i in ids if i in by_id]
    if len(ordered) < 2:
        raise HTTPException(status_code=404, detail="未找到足够的已完成财报")
    data = build_compare_xlsx(ordered)
    fname = f"财报横向对比_{len(ordered)}家.xlsx"
    quoted = urllib.parse.quote(fname, safe="")
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quoted}"},
    )


@router.post("/compare/chat/stream", summary="多财报 / 跨年度联合 RAG 智能问答（SSE 流式输出）")
def compare_chat_stream(
    req: CompareChatRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    dedup_ids = list(dict.fromkeys(req.report_ids))
    reports = (
        db.query(Report)
        .options(defer(Report.analysis), defer(Report.business_profile))
        .filter(Report.user_id == current_user.id, Report.id.in_(dedup_ids), Report.status == "done")
        .all()
    )
    by_id = {r.id: r for r in reports}
    ordered = [by_id[i] for i in dedup_ids if i in by_id]
    if len(ordered) < 2:
        raise HTTPException(status_code=404, detail="请选择至少 2 份不同的已完成财报进行联合问答")

    # 预先组装摘要与懒加载分块（命中缓存时免查 MySQL text_chunks；流式输出前释放 DB 连接）
    summaries: List[str] = []
    entries: List[dict] = []
    for r in ordered:
        meta = {
            "company_name": r.company_name,
            "stock_code": r.stock_code,
            "year": r.year,
            "currency": ((r.financials or {}).get("currency") or "CNY").upper(),
        }
        summaries.append(
            llm.build_data_summary(meta, (r.financials or {}).get("items", {}), (r.indicators or {}).get("items", []), r.risks or [])
        )

        def _make_loader(rid: int):
            def _load():
                rows = db.query(TextChunk.page, TextChunk.content).filter(TextChunk.report_id == rid).order_by(TextChunk.id).all()
                return [(c.page, c.content) for c in rows]
            return _load

        entries.append({
            "report_id": r.id,
            "company_name": r.company_name or r.filename,
            "year": r.year,
            "version": str(r.updated_at or ""),
            "loader": _make_loader(r.id),
        })

    contexts = retriever.search_multi_reports(entries, req.question, k_per_report=3, k_total=8)
    db.close()
    mode = contexts[0].get("retrieval_mode", "bm25") if contexts else "bm25"
    RAG_QUERIES.labels(mode=mode).inc()
    history = [h.model_dump() for h in req.history]

    def event_gen():
        yield f"event: sources\ndata: {json.dumps(contexts, ensure_ascii=False)}\n\n"
        try:
            for chunk in llm.stream_answer_compare_question(summaries, contexts, req.question, history):
                yield f"event: delta\ndata: {json.dumps({'content': chunk}, ensure_ascii=False)}\n\n"
            yield f"event: done\ndata: {json.dumps({'retrieval_mode': mode}, ensure_ascii=False)}\n\n"
        except Exception as e:
            yield f"event: error\ndata: {json.dumps({'detail': str(e)}, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def merge_yearly_values_with_citations(reports: List[Report]):
    """汇总多年财务数据并记录每个年份的引用来源（报告 ID + 文件名/页码）。"""
    merged = merge_yearly_values(reports)
    citations = {}
    for r in reports:
        if not r.year:
            continue
        sections = (r.financials or {}).get("sections", {})
        pages = sorted({p for plist in sections.values() for p in (plist or [])})
        page_note = f"第{pages[0]}–{pages[-1]}页" if pages else ""
        citations[r.year] = {
            "report_id": r.id,
            "source_desc": f"{r.year}年报（{r.filename} {page_note}）".strip(),
        }
        prev_y = r.year - 1
        if prev_y not in citations:
            citations[prev_y] = {
                "report_id": r.id,
                "source_desc": f"引自 {r.year}年报上期对比列（{page_note}）".strip(),
            }
    return merged, citations


@router.get("/{stock_code}/sustainability", summary="近三年及以上盈利可持续性判定")
def company_sustainability(stock_code: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    reports = (
        db.query(Report)
        .options(defer(Report.analysis), defer(Report.business_profile), defer(Report.risks))
        .filter(Report.user_id == current_user.id, Report.stock_code == stock_code, Report.status == "done")
        .order_by(Report.year, Report.id)
        .all()
    )
    if not reports:
        raise HTTPException(status_code=404, detail="未找到该公司的已分析财报")
    merged, citations = merge_yearly_values_with_citations(reports)
    currency = ((reports[-1].financials or {}).get("currency") or "CNY").upper()
    is_fin = bool((reports[-1].indicators or {}).get("is_financial_company"))
    return evaluate_sustainability(
        stock_code, reports[-1].company_name, merged, citations, currency=currency, is_financial=is_fin
    )


@router.get("/{stock_code}/valuation", summary="估值分析（总市值/PE/PB/PS/股息率/PEG + 近5年分位 + 同业对比 + 合理价格区间与 DCF）")
def company_valuation(
    stock_code: str,
    price: Optional[float] = Query(None, gt=0, description="可选：手工测算股价"),
    total_shares_yi: Optional[float] = Query(None, gt=0, description="可选：手工测算总股本（亿股）"),
    dividend: Optional[float] = Query(None, ge=0, description="可选：手工测算每股股息"),
    wacc: float = Query(9.0, ge=4.0, le=20.0, description="DCF 折现率 WACC (%)"),
    growth_5y: Optional[float] = Query(None, ge=-10.0, le=30.0, description="可选：DCF 前 5 年自由现金流预期增速 (%)"),
    terminal_growth: float = Query(2.5, ge=0.0, le=6.0, description="DCF 永续增长率 (%)"),
    offline: bool = Query(False, description="仅使用手工参数与已解析财报离线测算"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    import re

    if not re.fullmatch(r"[A-Za-z0-9._\-]{1,16}", stock_code or ""):
        raise HTTPException(status_code=400, detail="非法的股票代码格式")
    reports = (
        db.query(Report)
        .options(defer(Report.analysis), defer(Report.business_profile), defer(Report.risks))
        .filter(Report.user_id == current_user.id, Report.stock_code == stock_code, Report.status == "done")
        .order_by(Report.year, Report.id)
        .all()
    )
    latest_fin = None
    company_name = None
    profit_cagr_3y = None
    report_currency = "CNY"
    is_financial = False
    if reports:
        company_name = reports[-1].company_name
        report_currency = ((reports[-1].financials or {}).get("currency") or "CNY").upper()
        is_financial = bool((reports[-1].indicators or {}).get("is_financial_company"))
        merged = merge_yearly_values(reports)
        years = sorted(merged)
        if years:
            latest_fin = merged[years[-1]]
            span = min(3, len(years) - 1) if len(years) >= 2 else 0
            if span >= 1:
                y_start = years[-1 - span]
                y_end = years[-1]
                actual_years = y_end - y_start
                if actual_years >= 1:
                    profit_cagr_3y = compute_cagr(
                        merged[y_end].get("net_profit"),
                        merged[y_start].get("net_profit"),
                        actual_years,
                    )
    # 释放数据库连接，避免外部行情接口耗时占用 MySQL 连接池
    db.close()
    return compute_valuation(
        stock_code=stock_code,
        company_name=company_name,
        latest_financials=latest_fin,
        profit_cagr_3y=profit_cagr_3y,
        manual_price=price,
        manual_total_shares_yi=total_shares_yi,
        manual_dividend=dividend,
        fetch_market=not offline,
        report_currency=report_currency,
        wacc_pct=wacc,
        growth_5y_pct=growth_5y,
        terminal_growth_pct=terminal_growth,
        is_financial=is_financial,
    )


@router.get("/{stock_code}/trend", summary="多年度财务趋势")
def company_trend(stock_code: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    reports = (
        db.query(Report)
        .options(defer(Report.analysis), defer(Report.business_profile), defer(Report.risks))
        .filter(Report.user_id == current_user.id, Report.stock_code == stock_code, Report.status == "done")
        .order_by(Report.year, Report.id)
        .all()
    )
    if not reports:
        raise HTTPException(status_code=404, detail="未找到该公司的已分析财报")
    merged = merge_yearly_values(reports)
    years = sorted(merged)
    indicator_series = {i.key: [] for i in INDICATORS}
    for y in years:
        cur_data = dict(merged[y])
        if (y - 3) in merged:
            cur_data["_revenue_cagr_3y"] = compute_cagr(
                cur_data.get("revenue") or cur_data.get("total_revenue"),
                merged[y - 3].get("revenue") or merged[y - 3].get("total_revenue"),
                3,
            )
            cur_data["_net_profit_cagr_3y"] = compute_cagr(
                cur_data.get("net_profit"), merged[y - 3].get("net_profit"), 3
            )
        values = compute_indicators(cur_data, merged.get(y - 1, {}))
        for k, v in values.items():
            indicator_series[k].append(v)
    trend_currency = ((reports[-1].financials or {}).get("currency") or "CNY").upper()
    fcf_yi_unit = currency_yi_unit(trend_currency)
    return {
        "stock_code": stock_code,
        "company_name": reports[-1].company_name,
        "currency": trend_currency,
        "years": years,
        "report_years": sorted({r.year for r in reports if r.year}),
        "financials": {
            k: {"name": ITEM_BY_KEY[k].name, "values": [merged[y].get(k) for y in years]} for k in TREND_ITEMS
        },
        "indicators": {
            i.key: {
                "name": i.name,
                "unit": fcf_yi_unit if i.key == "free_cash_flow" else i.unit,
                "category": i.category,
                "values": indicator_series[i.key],
            }
            for i in INDICATORS
        },
    }
