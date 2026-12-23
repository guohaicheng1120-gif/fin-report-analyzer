"""多年度趋势分析：汇总同一公司（股票代码）的多份年报，逐年计算财务指标。"""
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ..analysis.indicators import INDICATORS, compute_indicators
from ..auth import get_current_user
from ..database import get_db
from ..models import Report, User
from ..parser.items import ITEM_BY_KEY
from ..schemas import CompanyBrief

router = APIRouter(prefix="/api/companies", tags=["公司趋势"])

TREND_ITEMS = [
    "revenue", "net_profit", "parent_net_profit", "operating_cash_flow",
    "total_assets", "total_liabilities", "total_equity",
]


@router.get("", response_model=List[CompanyBrief], summary="已分析的公司列表")
def list_companies(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = (
        db.query(Report)
        .filter(Report.user_id == current_user.id, Report.status == "done", Report.stock_code.isnot(None))
        .order_by(Report.year)
        .all()
    )
    groups: Dict[str, CompanyBrief] = {}
    for r in rows:
        g = groups.get(r.stock_code)
        if g is None:
            g = groups[r.stock_code] = CompanyBrief(stock_code=r.stock_code, company_name=r.company_name, years=[], report_count=0)
        if r.year and r.year not in g.years:
            g.years.append(r.year)
        g.report_count += 1
        g.company_name = r.company_name or g.company_name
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


@router.get("/compare", summary="多公司/多报告横向对比")
def compare_reports(
    report_ids: str = Query(..., description="逗号分隔的报告 ID，例如 1,2,3"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        ids = [int(x.strip()) for x in report_ids.split(",") if x.strip()]
    except ValueError:
        raise HTTPException(status_code=400, detail="report_ids 必须为逗号分隔的数字")
    if len(ids) < 2 or len(ids) > 5:
        raise HTTPException(status_code=400, detail="请选择 2~5 份已完成的财报进行横向对比")

    reports = (
        db.query(Report)
        .filter(Report.user_id == current_user.id, Report.id.in_(ids), Report.status == "done")
        .all()
    )
    by_id = {r.id: r for r in reports}
    ordered = [by_id[i] for i in ids if i in by_id]
    if len(ordered) < 2:
        raise HTTPException(status_code=404, detail="未找到足够的已完成财报")

    compare_keys = [
        "gross_margin", "net_margin", "roe", "roa", "debt_ratio",
        "current_ratio", "revenue_growth", "net_profit_growth", "cash_to_profit",
    ]
    series = []
    for r in ordered:
        fin = (r.financials or {}).get("items", {})
        ind_map = {x["key"]: x for x in (r.indicators or {}).get("items", [])}
        series.append({
            "report_id": r.id,
            "label": f"{r.company_name or r.filename} ({r.year or '—'})",
            "company_name": r.company_name or r.filename,
            "stock_code": r.stock_code,
            "year": r.year,
            "scores": (r.indicators or {}).get("scores", {}),
            "financials": {
                k: fin.get(k, {}).get("current") for k in ["revenue", "net_profit", "operating_cash_flow", "total_assets", "total_equity"]
            },
            "indicators": {k: ind_map.get(k, {}).get("value") for k in compare_keys},
            "risk_count": len(r.risks or []),
        })
    return {"items": series}


@router.get("/{stock_code}/trend", summary="多年度财务趋势")
def company_trend(stock_code: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    reports = (
        db.query(Report)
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
        values = compute_indicators(merged[y], merged.get(y - 1, {}))
        for k, v in values.items():
            indicator_series[k].append(v)
    return {
        "stock_code": stock_code,
        "company_name": reports[-1].company_name,
        "years": years,
        "report_years": sorted({r.year for r in reports if r.year}),
        "financials": {
            k: {"name": ITEM_BY_KEY[k].name, "values": [merged[y].get(k) for y in years]} for k in TREND_ITEMS
        },
        "indicators": {
            i.key: {"name": i.name, "unit": i.unit, "category": i.category, "values": indicator_series[i.key]}
            for i in INDICATORS
        },
    }
