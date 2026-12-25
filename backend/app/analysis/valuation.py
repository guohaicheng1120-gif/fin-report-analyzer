"""估值分析模块：总市值、PE(TTM)、PB、PS、股息率、PEG + 近 5 年历史分位 + 申万二级行业对比 + 低估/合理/高估分档。

数据源：东方财富数据中心（RPT_VALUEANALYSIS_DET / RPT_SHAREBONUS_DET），自带 30 分钟内存缓存与手动参数兜底。
"""
import logging
import threading
import time
from datetime import date, timedelta
from statistics import mean, median
from typing import Dict, List, Optional, Tuple

import httpx

logger = logging.getLogger(__name__)

_DC_URL = "https://datacenter-web.eastmoney.com/api/data/v1/get"
_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

# 进程内缓存：stock_code -> (timestamp, payload)
_CACHE: Dict[str, Tuple[float, dict]] = {}
_CACHE_LOCK = threading.Lock()
_CACHE_TTL = 1800  # 30 分钟


def _dc_get(params: dict, timeout: float = 12.0) -> List[dict]:
    with httpx.Client(timeout=timeout, trust_env=False, headers=_HEADERS, follow_redirects=True) as client:
        resp = client.get(_DC_URL, params=params)
        resp.raise_for_status()
        body = resp.json() or {}
        return (body.get("result") or {}).get("data") or []


def _num(x) -> Optional[float]:
    if x is None:
        return None
    try:
        v = float(x)
        return v if v == v else None  # 过滤 NaN
    except (TypeError, ValueError):
        return None


def _percentile(sorted_vals: List[float], target: Optional[float]) -> Optional[float]:
    if not sorted_vals or target is None:
        return None
    less_eq = sum(1 for v in sorted_vals if v <= target)
    return round(less_eq / len(sorted_vals) * 100, 1)


def _quantile(sorted_vals: List[float], q: float) -> Optional[float]:
    if not sorted_vals:
        return None
    idx = min(len(sorted_vals) - 1, max(0, int(round((len(sorted_vals) - 1) * q))))
    return round(sorted_vals[idx], 2)


def _stats(vals: List[float], lo: float, hi: float) -> dict:
    clean = sorted(v for v in vals if v is not None and lo < v < hi)
    if not clean:
        return {"count": 0, "mean": None, "median": None, "p20": None, "p80": None, "min": None, "max": None}
    return {
        "count": len(clean),
        "mean": round(mean(clean), 2),
        "median": round(median(clean), 2),
        "p20": _quantile(clean, 0.2),
        "p80": _quantile(clean, 0.8),
        "min": round(clean[0], 2),
        "max": round(clean[-1], 2),
        "_sorted": clean,
    }


def _fetch_market_bundle(stock_code: str) -> dict:
    """从东方财富数据中心拉取最新行情估值、近 5 年历史估值、申万二级行业同行估值与分红记录。"""
    now = time.time()
    with _CACHE_LOCK:
        cached = _CACHE.get(stock_code)
        if cached and now - cached[0] < _CACHE_TTL:
            return cached[1]

    bundle: dict = {"ok": False, "error": None, "latest": None, "history": [], "peers": [], "dividends": []}
    try:
        latest_rows = _dc_get({
            "reportName": "RPT_VALUEANALYSIS_DET",
            "columns": "SECURITY_CODE,SECURITY_NAME_ABBR,TRADE_DATE,CLOSE_PRICE,TOTAL_SHARES,TOTAL_MARKET_CAP,PE_TTM,PB_MRQ,PS_TTM,PEG_CAR,BOARD_CODE,BOARD_NAME",
            "filter": f'(SECURITY_CODE="{stock_code}")',
            "pageSize": 1,
            "sortColumns": "TRADE_DATE",
            "sortTypes": -1,
        })
        if not latest_rows:
            bundle["error"] = f"未在行情数据中心查到 {stock_code} 的估值记录"
            return bundle
        latest = latest_rows[0]
        bundle["latest"] = latest

        # 近 5 年日频估值历史
        start_5y = (date.today() - timedelta(days=365 * 5 + 5)).isoformat()
        bundle["history"] = _dc_get({
            "reportName": "RPT_VALUEANALYSIS_DET",
            "columns": "TRADE_DATE,CLOSE_PRICE,PE_TTM,PB_MRQ,PS_TTM",
            "filter": f"(SECURITY_CODE=\"{stock_code}\")(TRADE_DATE>='{start_5y}')",
            "pageSize": 1500,
            "sortColumns": "TRADE_DATE",
            "sortTypes": 1,
        })

        # 申万二级行业当日全部成分股估值
        bc = latest.get("BOARD_CODE")
        td = str(latest.get("TRADE_DATE") or "")[:10]
        if bc and td:
            bundle["peers"] = _dc_get({
                "reportName": "RPT_VALUEANALYSIS_DET",
                "columns": "SECURITY_CODE,SECURITY_NAME_ABBR,PE_TTM,PB_MRQ,PS_TTM,TOTAL_MARKET_CAP,BOARD_NAME",
                "filter": f"(BOARD_CODE=\"{bc}\")(TRADE_DATE='{td}')",
                "pageSize": 500,
            })

        # 近 2 年现金分红记录（计算股息率）
        try:
            bundle["dividends"] = _dc_get({
                "reportName": "RPT_SHAREBONUS_DET",
                "columns": "SECURITY_CODE,REPORT_DATE,PRETAX_BONUS_RMB,EX_DIVIDEND_DATE",
                "filter": f'(SECURITY_CODE="{stock_code}")',
                "pageSize": 10,
                "sortColumns": "REPORT_DATE",
                "sortTypes": -1,
            })
        except Exception as e:
            logger.warning("获取分红记录失败（%s）：%s", stock_code, e)

        bundle["ok"] = True
        with _CACHE_LOCK:
            _CACHE[stock_code] = (now, bundle)
    except Exception as e:
        logger.warning("拉取估值行情失败（%s）：%s", stock_code, e)
        bundle["error"] = f"外部行情接口暂不可用：{e}"
    return bundle


def _compute_dividend_per_share(dividends: List[dict]) -> Tuple[Optional[float], str]:
    """根据近 12 个月已除权分红（每 10 股派现 PRETAX_BONUS_RMB）估算每股年度现金股息。"""
    cutoff = (date.today() - timedelta(days=370)).isoformat()
    recent_12m = []
    latest_any = None
    for row in dividends:
        bonus = _num(row.get("PRETAX_BONUS_RMB"))
        if bonus is None or bonus <= 0:
            continue
        ex_date = str(row.get("EX_DIVIDEND_DATE") or "")[:10]
        per_share = bonus / 10.0
        if latest_any is None:
            latest_any = (per_share, str(row.get("REPORT_DATE") or "")[:10])
        if ex_date and ex_date >= cutoff:
            recent_12m.append((per_share, ex_date))
    if recent_12m:
        total = round(sum(x[0] for x in recent_12m), 4)
        return total, f"近12个月共 {len(recent_12m)} 次除权分红合计 {total:.2f} 元/股"
    if latest_any:
        return round(latest_any[0], 4), f"最近一期分红（{latest_any[1]}）{latest_any[0]:.2f} 元/股"
    return 0.0, "近两年无现金分红记录"


def _rel_pct(cur: Optional[float], ref: Optional[float]) -> Optional[float]:
    if cur is None or ref is None or ref == 0:
        return None
    return round((cur - ref) / abs(ref) * 100, 1)


def compute_valuation(
    stock_code: str,
    company_name: Optional[str],
    latest_financials: Optional[Dict[str, Optional[float]]] = None,
    profit_cagr_3y: Optional[float] = None,
    manual_price: Optional[float] = None,
    manual_total_shares_yi: Optional[float] = None,
    manual_dividend: Optional[float] = None,
    fetch_market: bool = True,
) -> dict:
    """计算公司估值指标、近 5 年分位、申万二级行业对比与低估/合理/高估综合判断。"""
    fin = latest_financials or {}
    is_ashare = bool(stock_code and len(stock_code) == 6 and stock_code.isdigit())
    if not is_ashare:
        bundle = {
            "ok": False,
            "error": f"当前标的（{stock_code}）为海外/美股代码，暂不支持东方财富 A 股申万行业自动拉取；可在下方输入最新股价与总股本进行估值测算。",
            "latest": None,
            "history": [],
            "peers": [],
            "dividends": [],
        }
    else:
        bundle = _fetch_market_bundle(stock_code) if fetch_market else {"ok": False, "error": "离线手工测算模式", "latest": None, "history": [], "peers": [], "dividends": []}
    latest = bundle.get("latest") or {}

    # 1. 股价与总股本（支持手工覆盖测算）
    market_price = _num(latest.get("CLOSE_PRICE"))
    market_shares = _num(latest.get("TOTAL_SHARES"))
    price = manual_price if (manual_price is not None and manual_price > 0) else market_price
    total_shares = (manual_total_shares_yi * 1e8) if (manual_total_shares_yi is not None and manual_total_shares_yi > 0) else market_shares
    is_manual = (manual_price is not None and manual_price > 0) or (manual_total_shares_yi is not None and manual_total_shares_yi > 0)

    if price is not None and total_shares is not None:
        market_cap = price * total_shares
    else:
        market_cap = _num(latest.get("TOTAL_MARKET_CAP"))

    # 2. 基于已解析财报的静态估值（可手工核对）
    pnp = fin.get("parent_net_profit") or fin.get("net_profit")
    peq = fin.get("parent_equity") or fin.get("total_equity")
    rev = fin.get("revenue") or fin.get("total_revenue")

    report_pe = round(market_cap / pnp, 2) if (market_cap and pnp and pnp > 0) else None
    report_pb = round(market_cap / peq, 2) if (market_cap and peq and peq > 0) else None
    report_ps = round(market_cap / rev, 2) if (market_cap and rev and rev > 0) else None

    # 3. 市场 TTM 估值（若用户输入了自定义测算股价，按股价比例同步缩放 TTM 估值）
    scale = (price / market_price) if (price and market_price and market_price > 0) else 1.0
    pe_ttm_raw = _num(latest.get("PE_TTM"))
    pb_mrq_raw = _num(latest.get("PB_MRQ"))
    ps_ttm_raw = _num(latest.get("PS_TTM"))

    pe_ttm = round(pe_ttm_raw * scale, 2) if pe_ttm_raw is not None else report_pe
    pb = round(pb_mrq_raw * scale, 2) if pb_mrq_raw is not None else report_pb
    ps = round(ps_ttm_raw * scale, 2) if ps_ttm_raw is not None else report_ps

    # 股息率
    if manual_dividend is not None and manual_dividend >= 0:
        dps, div_note = round(manual_dividend, 4), f"手工输入每股股息 {manual_dividend:.2f} 元"
    else:
        dps, div_note = _compute_dividend_per_share(bundle.get("dividends") or [])
    dividend_yield = round(dps / price * 100, 2) if (dps is not None and price and price > 0) else None

    # PEG = PE(TTM) / 净利润三年复合增速(%)；若无自算 3Y CAGR 则回退采用行情 PEG_CAR
    peg = None
    peg_source = "不适用（缺少正向净利润复合增速）"
    if pe_ttm is not None and pe_ttm > 0 and profit_cagr_3y is not None and profit_cagr_3y > 0:
        peg = round(pe_ttm / profit_cagr_3y, 2)
        peg_source = f"PE(TTM) {pe_ttm:.2f} / 净利润复合增速 {profit_cagr_3y:.2f}%"
    elif _num(latest.get("PEG_CAR")) is not None and _num(latest.get("PEG_CAR")) > 0:
        peg = round(_num(latest.get("PEG_CAR")) * scale, 2)
        peg_source = "东方财富一致预期 PEG"

    # 4. 近 5 年历史分位与时间序列
    history_rows = bundle.get("history") or []
    pe_hist_stats = _stats([_num(r.get("PE_TTM")) for r in history_rows], 0, 300)
    pb_hist_stats = _stats([_num(r.get("PB_MRQ")) for r in history_rows], 0, 50)
    ps_hist_stats = _stats([_num(r.get("PS_TTM")) for r in history_rows], 0, 100)

    pe_pct = _percentile(pe_hist_stats.pop("_sorted", []), pe_ttm if (pe_ttm and pe_ttm > 0) else None)
    pb_pct = _percentile(pb_hist_stats.pop("_sorted", []), pb if (pb and pb > 0) else None)
    ps_pct = _percentile(ps_hist_stats.pop("_sorted", []), ps if (ps and ps > 0) else None)

    # 抽样历史曲线（约 120 个点，前端流畅渲染）
    step = max(1, len(history_rows) // 120)
    chart_history = [
        {
            "date": str(r.get("TRADE_DATE") or "")[:10],
            "pe": round(_num(r.get("PE_TTM")), 2) if _num(r.get("PE_TTM")) is not None else None,
            "pb": round(_num(r.get("PB_MRQ")), 2) if _num(r.get("PB_MRQ")) is not None else None,
            "ps": round(_num(r.get("PS_TTM")), 2) if _num(r.get("PS_TTM")) is not None else None,
        }
        for r in history_rows[::step]
    ]
    if history_rows and (not chart_history or chart_history[-1]["date"] != str(history_rows[-1].get("TRADE_DATE") or "")[:10]):
        last = history_rows[-1]
        chart_history.append({
            "date": str(last.get("TRADE_DATE") or "")[:10],
            "pe": round(_num(last.get("PE_TTM")), 2) if _num(last.get("PE_TTM")) is not None else None,
            "pb": round(_num(last.get("PB_MRQ")), 2) if _num(last.get("PB_MRQ")) is not None else None,
            "ps": round(_num(last.get("PS_TTM")), 2) if _num(last.get("PS_TTM")) is not None else None,
        })

    # 5. 申万二级行业均值与中位数
    peers = bundle.get("peers") or []
    ind_pe = _stats([_num(r.get("PE_TTM")) for r in peers], 0, 300)
    ind_pb = _stats([_num(r.get("PB_MRQ")) for r in peers], 0, 50)
    ind_ps = _stats([_num(r.get("PS_TTM")) for r in peers], 0, 100)
    for d in (ind_pe, ind_pb, ind_ps):
        d.pop("_sorted", None)

    top_peers = sorted(
        [
            {
                "code": r.get("SECURITY_CODE"),
                "name": r.get("SECURITY_NAME_ABBR"),
                "market_cap_yi": round(_num(r.get("TOTAL_MARKET_CAP")) / 1e8, 2) if _num(r.get("TOTAL_MARKET_CAP")) else None,
                "pe_ttm": round(_num(r.get("PE_TTM")), 2) if _num(r.get("PE_TTM")) is not None else None,
                "pb": round(_num(r.get("PB_MRQ")), 2) if _num(r.get("PB_MRQ")) is not None else None,
                "ps": round(_num(r.get("PS_TTM")), 2) if _num(r.get("PS_TTM")) is not None else None,
            }
            for r in peers
        ],
        key=lambda x: x["market_cap_yi"] or 0,
        reverse=True,
    )[:12]

    # 6. “低估 / 合理 / 高估”综合分档与相对幅度（优先采用 PE(TTM)，亏损公司回退 PB）
    anchor = "PE(TTM)" if (pe_ttm is not None and pe_ttm > 0) else "PB"
    cur_val = pe_ttm if anchor == "PE(TTM)" else pb
    hist_med = pe_hist_stats["median"] if anchor == "PE(TTM)" else pb_hist_stats["median"]
    hist_pct = pe_pct if anchor == "PE(TTM)" else pb_pct
    ind_med = ind_pe["median"] if anchor == "PE(TTM)" else ind_pb["median"]
    ind_mean = ind_pe["mean"] if anchor == "PE(TTM)" else ind_pb["mean"]

    vs_hist_median_pct = _rel_pct(cur_val, hist_med)
    vs_ind_median_pct = _rel_pct(cur_val, ind_med)
    vs_ind_mean_pct = _rel_pct(cur_val, ind_mean)

    # 综合评分：历史分位占 50%，相对行业中位数占 50%（分值越低越便宜）
    signals = []
    if hist_pct is not None:
        signals.append(-1 if hist_pct < 30 else (1 if hist_pct > 70 else 0))
    if vs_ind_median_pct is not None:
        signals.append(-1 if vs_ind_median_pct < -15 else (1 if vs_ind_median_pct > 20 else 0))

    if not signals:
        rating, rating_code = "数据不足", "unknown"
    else:
        avg_sig = sum(signals) / len(signals)
        if avg_sig <= -0.5:
            rating, rating_code = "低估", "undervalued"
        elif avg_sig >= 0.5:
            rating, rating_code = "高估", "overvalued"
        else:
            rating, rating_code = "合理", "fair"

    reasons = []
    if cur_val is not None:
        reasons.append(f"当前以 {anchor} = {cur_val:.2f} 作为核心估值锚")
    if hist_pct is not None and vs_hist_median_pct is not None:
        dir_h = "高于" if vs_hist_median_pct >= 0 else "低于"
        reasons.append(f"处于近 5 年 {hist_pct:.1f}% 历史分位（{dir_h} 5 年中位数 {abs(vs_hist_median_pct):.1f}%）")
    if vs_ind_median_pct is not None:
        dir_i = "溢价" if vs_ind_median_pct >= 0 else "折价"
        ind_name = latest.get("BOARD_NAME") or "所属申万二级行业"
        reasons.append(f"较申万二级行业「{ind_name}」中位数（{ind_med}）{dir_i} {abs(vs_ind_median_pct):.1f}%")
    if peg is not None:
        reasons.append(f"PEG = {peg:.2f}（{peg_source}）")

    return {
        "stock_code": stock_code,
        "company_name": company_name or latest.get("SECURITY_NAME_ABBR") or stock_code,
        "market_ok": bundle["ok"],
        "market_error": bundle["error"],
        "is_manual": is_manual,
        "trade_date": str(latest.get("TRADE_DATE") or "")[:10] or None,
        "industry_name": latest.get("BOARD_NAME") or "未识别",
        "industry_code": latest.get("BOARD_CODE"),
        "industry_peer_count": len(peers),
        "quote": {
            "price": round(price, 2) if price is not None else None,
            "total_shares_yi": round(total_shares / 1e8, 4) if total_shares is not None else None,
            "market_cap_yi": round(market_cap / 1e8, 2) if market_cap is not None else None,
        },
        "metrics": {
            "pe_ttm": pe_ttm,
            "pe_report": report_pe,
            "pb": pb,
            "pb_report": report_pb,
            "ps": ps,
            "ps_report": report_ps,
            "dividend_per_share": dps,
            "dividend_yield": dividend_yield,
            "dividend_note": div_note,
            "peg": peg,
            "peg_source": peg_source,
        },
        "history_5y": {
            "pe": {**pe_hist_stats, "percentile": pe_pct, "vs_median_pct": _rel_pct(pe_ttm, pe_hist_stats["median"])},
            "pb": {**pb_hist_stats, "percentile": pb_pct, "vs_median_pct": _rel_pct(pb, pb_hist_stats["median"])},
            "ps": {**ps_hist_stats, "percentile": ps_pct, "vs_median_pct": _rel_pct(ps, ps_hist_stats["median"])},
            "series": chart_history,
        },
        "industry": {
            "name": latest.get("BOARD_NAME") or "未识别",
            "pe": {**ind_pe, "vs_median_pct": _rel_pct(pe_ttm, ind_pe["median"]), "vs_mean_pct": _rel_pct(pe_ttm, ind_pe["mean"])},
            "pb": {**ind_pb, "vs_median_pct": _rel_pct(pb, ind_pb["median"]), "vs_mean_pct": _rel_pct(pb, ind_pb["mean"])},
            "ps": {**ind_ps, "vs_median_pct": _rel_pct(ps, ind_ps["median"]), "vs_mean_pct": _rel_pct(ps, ind_ps["mean"])},
            "top_peers": top_peers,
        },
        "assessment": {
            "anchor": anchor,
            "rating": rating,
            "rating_code": rating_code,
            "hist_percentile": hist_pct,
            "vs_hist_median_pct": vs_hist_median_pct,
            "vs_industry_median_pct": vs_ind_median_pct,
            "vs_industry_mean_pct": vs_ind_mean_pct,
            "summary": "；".join(reasons) + "。" if reasons else "缺少有效行情或财报数据，可手动输入股价与总股本进行估值测算。",
        },
    }
