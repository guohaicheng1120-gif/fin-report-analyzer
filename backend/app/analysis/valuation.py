"""估值分析模块：总市值、PE(TTM)、PB、PS、股息率、PEG + 近 5 年历史分位 + 申万二级行业对比 + 低估/合理/高估分档。

数据源：东方财富数据中心（RPT_VALUEANALYSIS_DET / RPT_SHAREBONUS_DET），自带 30 分钟内存缓存与手动参数兜底。
"""
import logging
import math
import re
import threading
import time
from collections import OrderedDict
from datetime import date, timedelta
from statistics import mean, median
from typing import Dict, List, Optional, Tuple

import httpx

logger = logging.getLogger(__name__)

_DC_URL = "https://datacenter-web.eastmoney.com/api/data/v1/get"
_QT_URL = "https://qt.gtimg.cn/q="
_US_KLINE_URL = "https://web.ifzq.gtimg.cn/appstock/app/usfqkline/get"
_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

# 美股代表性行业同业估值对照篮子（用于自动计算同业均值/中位数）
_US_INDUSTRY_BASKETS: List[Tuple[str, List[str]]] = [
    ("美股科技与人工智能", ["AAPL", "MSFT", "NVDA", "GOOGL", "META", "AMZN", "ORCL", "CRM", "ADBE", "NFLX"]),
    ("全球半导体产业链", ["NVDA", "TSM", "ASML", "AVGO", "AMD", "QCOM", "TXN", "INTC", "AMAT", "MU"]),
    ("中概与全球电商零售", ["BABA", "JD", "PDD", "AMZN", "WMT", "COST", "HD", "TGT", "SHOP", "MELI"]),
    ("美国大型金融与银行", ["JPM", "BAC", "WFC", "GS", "MS", "C", "BLK", "SCHW", "AXP", "V"]),
    ("全球生物医药与医疗", ["JNJ", "NVO", "LLY", "UNH", "MRK", "ABBV", "PFE", "TMO", "ABT", "AMGN"]),
    ("全球消费品与饮料", ["KO", "PEP", "PG", "WMT", "COST", "MCD", "SBUX", "NKE", "DIS", "PM"]),
    ("工业制造与新能源汽车", ["TSLA", "CAT", "DE", "HON", "GE", "UNP", "BA", "LMT", "F", "GM"]),
]

# 进程内 LRU 缓存：stock_code -> (timestamp, payload)
_CACHE: "OrderedDict[str, Tuple[float, dict]]" = OrderedDict()
_CACHE_LOCK = threading.Lock()
_CACHE_TTL = 1800  # 30 分钟
_CACHE_MAX = 48
_CODE_SAFE_RE = re.compile(r"^[A-Za-z0-9._\-]{1,16}$")


def _cache_get(key: str) -> Optional[dict]:
    now = time.time()
    with _CACHE_LOCK:
        entry = _CACHE.get(key)
        if entry and now - entry[0] < _CACHE_TTL:
            _CACHE.move_to_end(key)
            return dict(entry[1])
        if entry:
            _CACHE.pop(key, None)
    return None


def _cache_set(key: str, val: dict) -> None:
    now = time.time()
    with _CACHE_LOCK:
        _CACHE[key] = (now, dict(val))
        _CACHE.move_to_end(key)
        while len(_CACHE) > _CACHE_MAX:
            _CACHE.popitem(last=False)


def _dc_get(params: dict, timeout: float = 12.0) -> List[dict]:
    with httpx.Client(timeout=timeout, trust_env=False, headers=_HEADERS, follow_redirects=True) as client:
        resp = client.get(_DC_URL, params=params)
        resp.raise_for_status()
        body = resp.json() or {}
        return (body.get("result") or {}).get("data") or []


def _num(x) -> Optional[float]:
    if x is None or isinstance(x, bool):
        return None
    try:
        v = float(x)
        return v if math.isfinite(v) else None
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
    if not _CODE_SAFE_RE.match(stock_code or ""):
        return {"ok": False, "error": "非法的股票代码", "latest": None, "history": [], "peers": [], "dividends": []}
    cached = _cache_get(stock_code)
    if cached is not None:
        return cached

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
        _cache_set(stock_code, bundle)
    except Exception as e:
        logger.warning("拉取估值行情失败（%s）：%s", stock_code, e)
        bundle["error"] = f"外部行情接口暂不可用：{e}"
    return bundle


def _parse_qt_us_line(line: str) -> Optional[dict]:
    """解析腾讯行情美股字段（价格、PE、PB、总市值亿美元、股息率%）。"""
    if "=" not in line or "~" not in line:
        return None
    parts = line.split("~")
    if len(parts) < 53:
        return None
    price = _num(parts[3])
    if not price or price <= 0:
        return None
    mcap_yi = _num(parts[45]) or _num(parts[44])
    pe_ttm = _num(parts[39])
    pb = _num(parts[51])
    div_yield = _num(parts[52])
    # 仅剥离腾讯交易所后缀 (.OQ/.N/.AM/.PK)，保留 BRK.B 等股别后缀并归一化为 BRK-B 兼容匹配
    raw_sym = (parts[2] if len(parts) > 2 else "").upper()
    raw_code = re.sub(r"\.(OQ|N|AM|PK|NY)$", "", raw_sym)
    trade_dt = str(parts[30] or "")[:10] if len(parts) > 30 else ""
    return {
        "SECURITY_CODE": raw_code,
        "SECURITY_NAME_ABBR": (parts[1] or raw_code).strip(),
        "TRADE_DATE": trade_dt or date.today().isoformat(),
        "CLOSE_PRICE": price,
        "TOTAL_MARKET_CAP": mcap_yi * 1e8 if mcap_yi else None,
        "TOTAL_SHARES": (mcap_yi * 1e8 / price) if (mcap_yi and price) else None,
        "PE_TTM": pe_ttm if (pe_ttm and pe_ttm > 0) else None,
        "PB_MRQ": pb if (pb and pb > 0) else None,
        "PS_TTM": None,
        "PEG_CAR": None,
        "DIV_YIELD_PCT": div_yield if (div_yield is not None and div_yield >= 0) else None,
    }


def _us_basket_for(ticker: str) -> Tuple[str, List[str]]:
    t = ticker.upper()
    for name, members in _US_INDUSTRY_BASKETS:
        if t in members:
            return name, members
    return "美股核心大盘对照", ["AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "TSLA", "JPM", "WMT", "JNJ"]


def _fetch_us_market_bundle(ticker: str) -> dict:
    """拉取美股实时行情、同业对照估值与近 5 年周频价格序列（基于腾讯金融接口，国内直连无需翻墙）。"""
    t = (ticker or "").strip().upper()
    if not _CODE_SAFE_RE.match(t):
        return {"ok": False, "error": "非法的股票代码", "latest": None, "history": [], "peers": [], "dividends": [], "quote_currency": "USD"}
    cache_key = f"US:{t}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached

    bundle: dict = {
        "ok": False,
        "error": None,
        "latest": None,
        "history": [],
        "peers": [],
        "dividends": [],
        "quote_currency": "USD",
        "history_is_price_proxy": True,
    }
    ind_name, basket = _us_basket_for(t)
    # 腾讯美股代码对 BRK-B 采用 BRK.B
    qt_t = t.replace("-", ".")
    query_syms = [qt_t] + [m.replace("-", ".") for m in basket if m.replace("-", ".") != qt_t]
    try:
        with httpx.Client(timeout=12.0, trust_env=False, headers=_HEADERS, follow_redirects=True) as client:
            r = client.get(_QT_URL + ",".join(f"us{s}" for s in query_syms))
            r.raise_for_status()
            text_body = r.content.decode("gb18030", errors="replace")
            parsed = {}
            for line in text_body.splitlines():
                row = _parse_qt_us_line(line)
                if row and row["SECURITY_CODE"]:
                    parsed[row["SECURITY_CODE"]] = row
                    parsed[row["SECURITY_CODE"].replace(".", "-")] = row

            latest = parsed.get(t) or parsed.get(qt_t)
            if not latest:
                bundle["error"] = f"未在行情接口查到美股 {t} 的实时报价"
                return bundle
            latest["BOARD_NAME"] = ind_name
            latest["BOARD_CODE"] = "US_PEER"
            bundle["latest"] = latest
            seen_peer = set()
            peers_list = []
            for s in query_syms:
                row = parsed.get(s)
                if row and row["SECURITY_CODE"] not in seen_peer:
                    seen_peer.add(row["SECURITY_CODE"])
                    peers_list.append(row)
            bundle["peers"] = peers_list

            # 拉取近 5 年周频收盘价（作为价格走势参考；不构造伪 EPS 恒定历史 PE 分位污染评级）
            klines = []
            for suffix in ("OQ", "N"):
                try:
                    rk = client.get(_US_KLINE_URL, params={"param": f"us{qt_t}.{suffix},week,,,260,qfq"})
                    if rk.status_code == 200:
                        data_node = ((rk.json() or {}).get("data") or {}).get(f"us{qt_t}.{suffix}") or {}
                        klines = data_node.get("qfqweek") or data_node.get("week") or []
                        if klines:
                            break
                except Exception:
                    continue

            cur_p = latest.get("CLOSE_PRICE")
            cur_pe = latest.get("PE_TTM")
            cur_pb = latest.get("PB_MRQ")
            hist = []
            for row in klines:
                if not isinstance(row, list) or len(row) < 3:
                    continue
                dt_s = str(row[0])[:10]
                cl = _num(row[2])
                if not cl or cl <= 0 or not cur_p:
                    continue
                ratio = cl / cur_p
                hist.append({
                    "TRADE_DATE": dt_s,
                    "CLOSE_PRICE": cl,
                    "PE_TTM": round(cur_pe * ratio, 2) if cur_pe else None,
                    "PB_MRQ": round(cur_pb * ratio, 2) if cur_pb else None,
                    "PS_TTM": None,
                })
            bundle["history"] = hist
            bundle["ok"] = True
            _cache_set(cache_key, bundle)
    except Exception as e:
        logger.warning("拉取美股行情失败（%s）：%s", t, e)
        bundle["error"] = f"美股行情接口暂不可用：{e}"
    return bundle


def _compute_fair_value_and_dcf(
    price: Optional[float],
    total_shares: Optional[float],
    anchor: str,
    cur_val: Optional[float],
    hist_stats: dict,
    ind_med: Optional[float],
    fin: Dict[str, Optional[float]],
    profit_cagr_3y: Optional[float],
    quote_currency: str,
    report_currency: str,
    wacc_pct: float = 9.0,
    growth_5y_pct: Optional[float] = None,
    terminal_growth_pct: float = 2.5,
    is_financial: bool = False,
) -> Tuple[dict, dict]:
    """计算相对估值合理价格区间（安全边际）与两阶段自由现金流折现（DCF）内在价值。"""
    fair_value: dict = {"available": False, "anchor": anchor}
    if price and price > 0 and cur_val and cur_val > 0:
        unit_metric = price / cur_val  # EPS(TTM) 或 BVPS
        p20 = hist_stats.get("p20")
        med = hist_stats.get("median")
        p80 = hist_stats.get("p80")
        low_p = round(p20 * unit_metric, 2) if p20 else None
        mid_p = round(med * unit_metric, 2) if med else None
        high_p = round(p80 * unit_metric, 2) if p80 else None
        ind_p = round(ind_med * unit_metric, 2) if ind_med else None
        # 综合合理中枢：历史中位价与行业中位价均值（缺一项时用可得项）
        anchors = [x for x in (mid_p, ind_p) if x is not None and x > 0]
        fair_mid = round(sum(anchors) / len(anchors), 2) if anchors else None
        mos = round((fair_mid - price) / fair_mid * 100, 1) if (fair_mid and fair_mid > 0) else None
        if any(x is not None for x in (low_p, mid_p, ind_p, high_p)):
            fair_value = {
                "available": True,
                "anchor": anchor,
                "hist_p20_price": low_p,
                "hist_median_price": mid_p,
                "hist_p80_price": high_p,
                "industry_median_price": ind_p,
                "fair_mid_price": fair_mid,
                "margin_of_safety_pct": mos,
            }

    # 两阶段 FCF DCF 模型（严格要求报表单币种与行情币种一致，且 FCF > 0、WACC > g_term）
    dcf: dict = {"applicable": False, "reason": "缺少自由现金流或总股本数据"}
    ocf = fin.get("operating_cash_flow")
    capex = fin.get("capex") or 0.0
    fcf = (ocf - capex) if ocf is not None else None
    same_currency = (quote_currency or "CNY").upper() == (report_currency or "CNY").upper()

    if is_financial:
        dcf["reason"] = "银行/保险/证券等金融企业资本结构与现金流特征特殊，不适用自由现金流折现(DCF)模型，建议结合 PB-ROE 与股息率评估"
    elif not same_currency:
        dcf["reason"] = f"财报币种（{report_currency}）与股价币种（{quote_currency}）不同，暂跳过跨币种 DCF 折现以避免汇率误差"
    elif fcf is None or fcf <= 0:
        dcf["reason"] = "最新财年自由现金流（OCF − CapEx）为负或缺失，不适用自由现金流折现模型"
    elif not total_shares or total_shares <= 0:
        dcf["reason"] = "缺少总股本数据，无法折算每股内在价值"
    elif wacc_pct <= terminal_growth_pct + 0.5:
        dcf["reason"] = "折现率 WACC 必须高于永续增长率"
    else:
        if growth_5y_pct is not None:
            g1_pct = max(-10.0, min(30.0, float(growth_5y_pct)))
            g1_source = "用户自定义 5 年预期增速"
        elif profit_cagr_3y is not None and profit_cagr_3y > 0:
            g1_pct = round(max(3.0, min(18.0, profit_cagr_3y * 0.7)), 1)
            g1_source = f"基于历史复合增速审慎折算（{profit_cagr_3y:.1f}% × 0.7，封顶 18%）"
        else:
            g1_pct = 8.0
            g1_source = "保守默认中性增速 8.0%"

        r = wacc_pct / 100.0
        g1 = g1_pct / 100.0
        gt = terminal_growth_pct / 100.0

        pv_stage1 = 0.0
        cur_fcf = fcf
        for yr in range(1, 6):
            cur_fcf = cur_fcf * (1.0 + g1)
            pv_stage1 += cur_fcf / ((1.0 + r) ** yr)
        terminal_val = cur_fcf * (1.0 + gt) / (r - gt)
        pv_terminal = terminal_val / ((1.0 + r) ** 5)
        enterprise_val = pv_stage1 + pv_terminal

        # 加上货币资金、扣除短期借款及非流动负债（长期债务保守代理，避免高负债公司虚高）
        cash = fin.get("cash") or 0.0
        st_debt = fin.get("short_term_loans") or 0.0
        lt_debt = fin.get("non_current_liabilities") or 0.0
        equity_val = max(0.0, enterprise_val + cash - st_debt - lt_debt)
        intrinsic_price = round(equity_val / total_shares, 2)
        dcf_mos = round((intrinsic_price - price) / price * 100, 1) if (price and price > 0) else None
        capex_note = "（未提取到资本开支，按 CapEx=0 保守估算）" if fin.get("capex") is None else ""
        dcf = {
            "applicable": True,
            "fcf_yi": round(fcf / 1e8, 2),
            "wacc_pct": round(wacc_pct, 2),
            "growth_5y_pct": round(g1_pct, 2),
            "growth_source": g1_source + capex_note,
            "terminal_growth_pct": round(terminal_growth_pct, 2),
            "pv_stage1_yi": round(pv_stage1 / 1e8, 2),
            "pv_terminal_yi": round(pv_terminal / 1e8, 2),
            "intrinsic_equity_yi": round(equity_val / 1e8, 2),
            "intrinsic_price": intrinsic_price,
            "margin_of_safety_pct": dcf_mos,
            "formula": "V = Σ[FCFₜ / (1+WACC)ᵗ] + [FCF₅×(1+g) / (WACC−g)] / (1+WACC)⁵ + 货币资金 − 有息/长期负债",
        }
    return fair_value, dcf


def _compute_dividend_per_share(dividends: List[dict]) -> Tuple[Optional[float], str]:
    """根据近 12 个月已除权分红（每 10 股派现 PRETAX_BONUS_RMB）估算每股年度现金股息，按报告期去重防双计。"""
    today_s = date.today().isoformat()
    cutoff = (date.today() - timedelta(days=365)).isoformat()
    recent_12m = []
    seen_periods = set()
    latest_any = None
    for row in dividends:
        bonus = _num(row.get("PRETAX_BONUS_RMB"))
        if bonus is None or bonus <= 0:
            continue
        ex_date = str(row.get("EX_DIVIDEND_DATE") or "")[:10]
        rep_date = str(row.get("REPORT_DATE") or "")[:10]
        per_share = bonus / 10.0
        if latest_any is None:
            latest_any = (per_share, rep_date)
        if ex_date and cutoff <= ex_date <= today_s:
            dedup_key = rep_date or ex_date
            if dedup_key in seen_periods:
                continue
            seen_periods.add(dedup_key)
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
    report_currency: str = "CNY",
    wacc_pct: float = 9.0,
    growth_5y_pct: Optional[float] = None,
    terminal_growth_pct: float = 2.5,
    is_financial: bool = False,
) -> dict:
    """计算公司估值指标、近 5 年分位、同业对比、合理价格区间、DCF 内在价值与低估/合理/高估综合判断（兼容 A 股与美股）。"""
    fin = latest_financials or {}
    is_ashare = bool(stock_code and len(stock_code) == 6 and stock_code.isdigit())
    is_hk = bool(stock_code and len(stock_code) == 5 and stock_code.isdigit())
    if is_ashare:
        quote_currency = "CNY"
        bundle = _fetch_market_bundle(stock_code) if fetch_market else {"ok": False, "error": "离线手工测算模式", "latest": None, "history": [], "peers": [], "dividends": []}
    elif is_hk:
        quote_currency = "HKD"
        bundle = {"ok": False, "error": "港股暂不支持自动实时行情，请使用下方手工输入股价与总股本测算", "latest": None, "history": [], "peers": [], "dividends": []}
    else:
        quote_currency = "USD"
        bundle = _fetch_us_market_bundle(stock_code) if fetch_market else {"ok": False, "error": "离线手工测算模式", "latest": None, "history": [], "peers": [], "dividends": []}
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

    # 2. 基于已解析财报的静态估值（仅在财报币种与行情币种一致时直接相除，避免 CNY/USD 混除）
    same_cur = (quote_currency or "CNY").upper() == (report_currency or "CNY").upper()
    pnp = fin.get("parent_net_profit") if fin.get("parent_net_profit") is not None else fin.get("net_profit")
    peq = fin.get("parent_equity") if fin.get("parent_equity") is not None else fin.get("total_equity")
    rev = fin.get("revenue") if fin.get("revenue") is not None else fin.get("total_revenue")

    report_pe = round(market_cap / pnp, 2) if (same_cur and market_cap and pnp and pnp > 0) else None
    report_pb = round(market_cap / peq, 2) if (same_cur and market_cap and peq and peq > 0) else None
    report_ps = round(market_cap / rev, 2) if (same_cur and market_cap and rev and rev > 0) else None

    # 3. 市场 TTM 估值（若用户输入了自定义测算股价或总股本，按市值比例同步缩放；过滤负值 PE/PB/PS 防止亏损/资不抵债误判“低估”）
    price_scale = (price / market_price) if (price and market_price and market_price > 0) else 1.0
    shares_scale = (total_shares / market_shares) if (total_shares and market_shares and market_shares > 0) else 1.0
    scale = price_scale * shares_scale
    pe_ttm_raw = _num(latest.get("PE_TTM"))
    pb_mrq_raw = _num(latest.get("PB_MRQ"))
    ps_ttm_raw = _num(latest.get("PS_TTM"))

    pe_ttm = round(pe_ttm_raw * scale, 2) if (pe_ttm_raw is not None and pe_ttm_raw > 0) else report_pe
    pb = round(pb_mrq_raw * scale, 2) if (pb_mrq_raw is not None and pb_mrq_raw > 0) else report_pb
    ps = round(ps_ttm_raw * scale, 2) if (ps_ttm_raw is not None and ps_ttm_raw > 0) else report_ps

    # 股息率（A 股用分红明细核算；美股行情直接提供实时股息率）
    if manual_dividend is not None and manual_dividend >= 0:
        dps, div_note = round(manual_dividend, 4), f"手工输入每股股息 {manual_dividend:.2f}"
        dividend_yield = round(dps / price * 100, 2) if (price and price > 0) else None
    elif not is_ashare and not is_hk and _num(latest.get("DIV_YIELD_PCT")) is not None:
        dy = round(float(latest["DIV_YIELD_PCT"]) / price_scale, 2) if price_scale > 0 else round(float(latest["DIV_YIELD_PCT"]), 2)
        dividend_yield = dy
        dps = round(price * dy / 100.0, 4) if price else None
        div_note = f"美股实时股息率 {dy:.2f}%"
    elif is_hk:
        dps, div_note = None, "港股暂不支持自动分红记录（可手工输入每股股息）"
        dividend_yield = None
    elif not fetch_market:
        dps, div_note = None, "离线测算模式（可手工输入每股股息）"
        dividend_yield = None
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

    # 6. “低估 / 合理 / 高估”综合分档与相对幅度（优先采用正 PE(TTM)，亏损公司回退正 PB；两者皆非正则不适用）
    is_price_proxy = bool(bundle.get("history_is_price_proxy"))
    anchor = "PE(TTM)" if (pe_ttm is not None and pe_ttm > 0) else ("PB" if (pb is not None and pb > 0) else "无有效估值锚")
    cur_val = pe_ttm if anchor == "PE(TTM)" else (pb if anchor == "PB" else None)
    hist_med = (pe_hist_stats["median"] if anchor == "PE(TTM)" else pb_hist_stats["median"]) if (cur_val and not is_price_proxy) else None
    hist_pct = (pe_pct if anchor == "PE(TTM)" else pb_pct) if (cur_val and not is_price_proxy) else None
    ind_med = (ind_pe["median"] if anchor == "PE(TTM)" else ind_pb["median"]) if cur_val else None
    ind_mean = (ind_pe["mean"] if anchor == "PE(TTM)" else ind_pb["mean"]) if cur_val else None

    vs_hist_median_pct = _rel_pct(cur_val, hist_med) if (cur_val and cur_val > 0) else None
    vs_ind_median_pct = _rel_pct(cur_val, ind_med) if (cur_val and cur_val > 0) else None
    vs_ind_mean_pct = _rel_pct(cur_val, ind_mean) if (cur_val and cur_val > 0) else None

    # 综合评分：A 股综合近 5 年真实历史分位 (50%) + 申万同行中位数 (50%)；美股基于同行中位数避免价格反推伪历史分位失真
    signals = []
    if cur_val is not None and cur_val > 0:
        if hist_pct is not None and not is_price_proxy:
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
    if cur_val is not None and cur_val > 0:
        reasons.append(f"当前以 {anchor} = {cur_val:.2f} 作为核心估值锚")
    elif pe_ttm_raw is not None and pe_ttm_raw <= 0 and (pb_mrq_raw is None or pb_mrq_raw <= 0):
        reasons.append("公司盈利与净资产均为负，不适用常规 PE/PB 相对估值")
    if hist_pct is not None and vs_hist_median_pct is not None and not is_price_proxy:
        dir_h = "高于" if vs_hist_median_pct >= 0 else "低于"
        reasons.append(f"处于近 5 年 {hist_pct:.1f}% 历史分位（{dir_h} 5 年中位数 {abs(vs_hist_median_pct):.1f}%）")
    elif is_price_proxy and bundle.get("history"):
        reasons.append("美股近 5 年曲线按当前 EPS 价格缩放仅作趋势参考，综合评级以美股同业中位数与 DCF 为准")
    if vs_ind_median_pct is not None:
        dir_i = "溢价" if vs_ind_median_pct >= 0 else "折价"
        ind_name = latest.get("BOARD_NAME") or ("所属申万二级行业" if is_ashare else "美股同业篮子")
        ind_prefix = "申万二级行业" if is_ashare else "美股同业"
        reasons.append(f"较{ind_prefix}「{ind_name}」中位数（{ind_med}）{dir_i} {abs(vs_ind_median_pct):.1f}%")
    if peg is not None:
        reasons.append(f"PEG = {peg:.2f}（{peg_source}）")

    anchor_hist = (pe_hist_stats if anchor == "PE(TTM)" else pb_hist_stats) if not is_price_proxy else {}
    fair_value, dcf = _compute_fair_value_and_dcf(
        price=price,
        total_shares=total_shares,
        anchor=anchor,
        cur_val=cur_val,
        hist_stats=anchor_hist,
        ind_med=ind_med,
        fin=fin,
        profit_cagr_3y=profit_cagr_3y,
        quote_currency=quote_currency,
        report_currency=report_currency,
        wacc_pct=wacc_pct,
        growth_5y_pct=growth_5y_pct,
        terminal_growth_pct=terminal_growth_pct,
        is_financial=is_financial,
    )

    if is_ashare:
        market_label = "A"
        quote_src = "东方财富实时行情接口"
        peer_src = f"申万二级行业「{latest.get('BOARD_NAME') or '未识别'}」{len(peers)} 家成分股"
    elif is_hk:
        market_label = "HK"
        quote_src = "港股手工测算口径（暂不支持自动实时行情）"
        peer_src = "港股同业暂不支持自动拉取"
    else:
        market_label = "US"
        quote_src = "腾讯美股行情接口"
        peer_src = f"美股同业篮子「{latest.get('BOARD_NAME') or '未识别'}」{len(peers)} 家代表公司"

    sources = [
        f"行情与市值：{'用户自定义手工情景参数' if is_manual else quote_src}"
        + (f"（截止 {str(latest.get('TRADE_DATE') or '')[:10]}）" if latest.get("TRADE_DATE") else ""),
        f"行业对照：{peer_src}",
        f"历史估值分位：{'基于当前 EPS/BPS 按近 5 年复权股价反推（仅作趋势参考）' if is_price_proxy else ('港股暂缺 5 年自动分位序列' if is_hk else '近 5 年日度 PE(TTM)/PB(MRQ)/PS(TTM) 真实估值序列')}",
        f"财务基数：公司已解析最新年度财报三大报表（报告币种 {(report_currency or 'CNY').upper()}）",
    ]

    return {
        "stock_code": stock_code,
        "company_name": company_name or latest.get("SECURITY_NAME_ABBR") or stock_code,
        "market": market_label,
        "quote_currency": quote_currency,
        "report_currency": (report_currency or "CNY").upper(),
        "market_ok": bundle["ok"],
        "market_error": bundle["error"],
        "is_manual": is_manual,
        "trade_date": str(latest.get("TRADE_DATE") or "")[:10] or None,
        "industry_name": latest.get("BOARD_NAME") or "未识别",
        "industry_code": latest.get("BOARD_CODE"),
        "industry_peer_count": len(peers),
        "sources": sources,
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
        "fair_value": fair_value,
        "dcf": dcf,
        "history_5y": {
            "is_price_proxy": is_price_proxy,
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
