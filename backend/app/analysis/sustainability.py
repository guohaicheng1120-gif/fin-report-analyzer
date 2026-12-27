"""盈利可持续性判定引擎：基于最近 3 个及以上年度的营收、净利润、经营现金流趋势与匹配度给出可核查判定。"""
from statistics import pstdev
from typing import Dict, List, Optional

from .indicators import compute_cagr, compute_indicators


def _rev(v: dict) -> Optional[float]:
    return v.get("revenue") if v.get("revenue") is not None else v.get("total_revenue")


def _growth(cur: Optional[float], prev: Optional[float]) -> Optional[float]:
    if cur is None or prev is None or prev == 0:
        return None
    return round((cur - prev) / abs(prev) * 100, 2)


_CUR_YI = {
    "CNY": "亿元",
    "USD": "亿美元",
    "HKD": "亿港元",
    "EUR": "亿欧元",
    "TWD": "亿新台币",
    "JPY": "亿日元",
    "GBP": "亿英镑",
    "DKK": "亿丹麦克朗",
}


def evaluate_sustainability(
    stock_code: str,
    company_name: Optional[str],
    merged_by_year: Dict[int, Dict[str, Optional[float]]],
    citations: Optional[Dict[int, dict]] = None,
    currency: str = "CNY",
    is_financial: bool = False,
) -> dict:
    """对最近 3~5 年财务数据评估盈利可持续性（支持多币种与金融业特性适配）。

    merged_by_year: {year: {item_key: float_in_yuan}}
    citations: {year: {"report_id": int, "source_desc": str}}
    """
    citations = citations or {}
    currency_norm = (currency or "CNY").upper()
    u_yi = _CUR_YI.get(currency_norm, f"亿{currency_norm}")
    years = sorted(merged_by_year)
    recent_years = years[-5:]  # 最多取最近 5 年

    series = []
    for idx, y in enumerate(recent_years):
        cur = merged_by_year[y]
        prev = merged_by_year.get(y - 1, {})
        ind = compute_indicators(cur, prev)
        rev = _rev(cur)
        np_ = cur.get("net_profit")
        pnp = cur.get("parent_net_profit")
        ocf = cur.get("operating_cash_flow")
        fcf = (ocf - (cur.get("capex") or 0)) if ocf is not None else None
        prev_rev = _rev(prev)
        prev_np = prev.get("net_profit")
        prev_ocf = prev.get("operating_cash_flow")
        series.append({
            "year": y,
            "revenue": rev,
            "net_profit": np_,
            "parent_net_profit": pnp,
            "operating_cash_flow": ocf,
            "free_cash_flow": fcf,
            "revenue_yoy": _growth(rev, prev_rev),
            "net_profit_yoy": _growth(np_, prev_np),
            "ocf_yoy": _growth(ocf, prev_ocf),
            "cash_to_profit": ind.get("cash_to_profit"),
            "gross_margin": ind.get("gross_margin"),
            "net_margin": ind.get("net_margin"),
            "roe": ind.get("roe"),
            "report_id": citations.get(y, {}).get("report_id"),
            "citation": citations.get(y, {}).get("source_desc", f"{y}年财报数据"),
        })

    enough_years = len(recent_years) >= 3
    # 计算复合增速：严格使用真实日历年差 (y_end - y_start)，防止缺失年份导致指数虚高
    idx_span = min(3, len(recent_years) - 1) if len(recent_years) >= 2 else 0
    span = 0
    rev_cagr = np_cagr = ocf_cagr = None
    if idx_span >= 1:
        y_end, y_start = recent_years[-1], recent_years[-1 - idx_span]
        span = y_end - y_start
        if span >= 1:
            rev_cagr = compute_cagr(_rev(merged_by_year[y_end]), _rev(merged_by_year[y_start]), span)
            np_cagr = compute_cagr(merged_by_year[y_end].get("net_profit"), merged_by_year[y_start].get("net_profit"), span)
            ocf_cagr = compute_cagr(
                merged_by_year[y_end].get("operating_cash_flow"),
                merged_by_year[y_start].get("operating_cash_flow"),
                span,
            )

    # 取最近 3 年（或全部可得年份）做四维度核查打分（满分 100）
    window = series[-3:] if len(series) >= 3 else series
    checks = []
    score = 0

    # 维度 1：盈利连续性（25 分）
    profits = [w["net_profit"] for w in window if w["net_profit"] is not None]
    pos_profit_cnt = sum(1 for x in profits if x > 0)
    if profits and pos_profit_cnt == len(profits):
        s1, st1 = 25, "pass"
        d1 = f"近 {len(profits)} 年净利润持续为正（最新 {profits[-1] / 1e8:.2f} {u_yi}），无亏损年度。"
    elif pos_profit_cnt >= max(1, len(profits) - 1):
        s1, st1 = 12, "warn"
        d1 = f"近 {len(profits)} 年中有 {pos_profit_cnt} 年盈利，存在阶段性业绩波动。"
    else:
        s1, st1 = 0, "fail"
        d1 = "近年多次出现亏损，盈利基础薄弱。"
    score += s1
    checks.append({"dimension": "盈利连续性", "score": s1, "max_score": 25, "status": st1, "detail": d1})

    # 维度 2：营收与利润成长匹配度（25 分）
    if rev_cagr is not None and np_cagr is not None:
        if rev_cagr >= 5 and np_cagr >= 5 and (rev_cagr - np_cagr) < 15:
            s2, st2 = 25, "pass"
            d2 = f"近 {span} 年营收复合增速 {rev_cagr:.2f}%、净利润复合增速 {np_cagr:.2f}%，收入与利润协同增长。"
        elif rev_cagr >= 0 and np_cagr >= 0:
            s2, st2 = 16, "warn"
            d2 = f"近 {span} 年营收复合增速 {rev_cagr:.2f}%、净利润复合增速 {np_cagr:.2f}%，整体保持正增长但增速偏缓或存在剪刀差。"
        else:
            s2, st2 = 6, "fail"
            d2 = f"近 {span} 年营收复合增速 {rev_cagr:.2f}%、净利润复合增速 {np_cagr:.2f}%，核心收入或利润出现萎缩。"
    else:
        s2, st2 = 10, "warn"
        d2 = "历史连续年度不足或存在亏损年度，无法计算完整复合增速。"
    score += s2
    checks.append({"dimension": "营收与利润匹配度", "score": s2, "max_score": 25, "status": st2, "detail": d2})

    # 维度 3：利润与经营现金流匹配度（30 分；严格按“同年度两项均非空”配对汇总，防止错位）
    paired_ocf = [(w["net_profit"], w["operating_cash_flow"]) for w in window if w["net_profit"] is not None and w["operating_cash_flow"] is not None]
    cum_np = sum(a for a, _ in paired_ocf)
    cum_ocf = sum(b for _, b in paired_ocf)
    cum_ratio = round(cum_ocf / cum_np, 2) if (paired_ocf and cum_np > 0) else None
    ocf_pos_cnt = sum(1 for _, b in paired_ocf if b > 0)
    if cum_ratio is not None and cum_ratio >= 0.9 and paired_ocf and ocf_pos_cnt == len(paired_ocf):
        s3, st3 = 30, "pass"
        d3 = f"近 {len(paired_ocf)} 年累计经营现金流 / 累计净利润 = {cum_ratio:.2f} 倍，且每年经营现金流均为正，利润含金量高。"
    elif is_financial and profits and pos_profit_cnt == len(profits):
        s3, st3 = 22, "pass"
        d3 = f"金融类企业经营现金流受存贷款及同业资金净变动影响较大（累计净现比 {cum_ratio if cum_ratio is not None else '—'}），结合持续盈利能力判定为稳健。"
    elif cum_ratio is not None and cum_ratio >= 0.6:
        s3, st3 = 18, "warn"
        d3 = f"近 {len(paired_ocf)} 年累计净现比为 {cum_ratio:.2f} 倍，现金回款尚可但与利润匹配度一般。"
    else:
        s3, st3 = 5, "fail"
        d3 = f"经营现金流持续偏弱或显著低于净利润（累计净现比 {cum_ratio if cum_ratio is not None else '不适用'}），需警惕应收账款或存货积压风险。"
    score += s3
    checks.append({"dimension": "现金流与利润匹配度", "score": s3, "max_score": 30, "status": st3, "detail": d3})

    # 维度 4：盈利质量与稳定性（20 分：毛利率波动 + ROE；不足 2 年样本不虚标 0.0% 波动满分）
    gms = [w["gross_margin"] for w in window if w["gross_margin"] is not None]
    roes = [w["roe"] for w in window if w["roe"] is not None]
    gm_std = round(pstdev(gms), 2) if len(gms) >= 2 else None
    avg_roe = round(sum(roes) / len(roes), 2) if roes else None
    if avg_roe is not None and avg_roe >= 12 and (is_financial or (gm_std is not None and gm_std <= 3.0)):
        s4, st4 = 20, "pass"
        d4 = (
            f"近 {len(window)} 年平均 ROE 为 {avg_roe:.2f}%（金融业不适用毛利率），盈利护城河稳固。"
            if is_financial
            else f"近 {len(window)} 年平均 ROE 为 {avg_roe:.2f}%，毛利率标准差仅 {gm_std:.2f}%，盈利护城河稳固。"
        )
    elif avg_roe is not None and avg_roe >= 6 and (is_financial or gm_std is None or gm_std <= 6.0):
        s4, st4 = 12, "warn"
        gm_note = f"，毛利率标准差 {gm_std:.2f}%" if gm_std is not None else "（毛利率年度样本不足 2 年，待补齐验证稳定性）"
        d4 = f"近 {len(window)} 年平均 ROE 为 {avg_roe:.2f}%{gm_note}，盈利稳定性中等。"
    else:
        s4, st4 = 4, "fail"
        gm_str = f"{gm_std:.2f}%" if gm_std is not None else "样本不足"
        d4 = f"平均 ROE（{avg_roe if avg_roe is not None else '—'}%）偏低或毛利率波动较大（标准差 {gm_str}），周期性较强。"
    score += s4
    checks.append({"dimension": "盈利质量与稳定性", "score": s4, "max_score": 20, "status": st4, "detail": d4})

    if score >= 75 and enough_years:
        verdict, level = "可持续盈利（高确定性）", "high"
    elif score >= 50:
        verdict, level = (
            "基本可持续（需关注波动）" if enough_years else "初步稳健（样本不足 3 年，置信度受限）",
            "medium",
        )
    else:
        verdict, level = "盈利可持续性偏弱（高风险）", "low"

    return {
        "stock_code": stock_code,
        "company_name": company_name,
        "currency": currency_norm,
        "is_financial": is_financial,
        "years": recent_years,
        "enough_years": enough_years,
        "cagr_span_years": span,
        "revenue_cagr": rev_cagr,
        "net_profit_cagr": np_cagr,
        "ocf_cagr": ocf_cagr,
        "cumulative_cash_to_profit": cum_ratio,
        "score": score,
        "verdict": verdict,
        "level": level,
        "summary": (
            f"基于 {recent_years[0]}–{recent_years[-1]} 年共 {len(recent_years)} 个年度财报数据评估，"
            f"{company_name or stock_code} 盈利可持续性综合得分 {score}/100，判定为「{verdict}」。"
            + ("" if enough_years else "（提示：当前样本不足 3 个完整年度，建议通过“在线一键获取”补齐近 3～5 年年报以提高结论置信度。）")
        ) if recent_years else "暂无足够年度数据。",
        "checks": checks,
        "series": series,
    }
