"""基于规则的财务风险识别（不依赖大模型，保证系统在无 API Key 时也能给出风险提示）。"""
from typing import Dict, List, Optional

Values = Dict[str, Optional[float]]


def _g(c: Values, p: Values, key: str) -> Optional[float]:
    a, b = c.get(key), p.get(key)
    if a is None or b is None or b == 0:
        return None
    return (a - b) / abs(b) * 100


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


def detect_risks(
    cur: Values,
    prev: Values,
    ind: Dict[str, Optional[float]],
    is_financial: bool = False,
    currency: str = "CNY",
) -> List[dict]:
    risks: List[dict] = []
    cur_code = (currency or "CNY").upper()
    u_yi = _CUR_YI.get(cur_code, f"亿{cur_code}")

    def add(level: str, category: str, title: str, detail: str):
        risks.append({"level": level, "category": category, "title": title, "detail": detail})

    # 银行/保险/证券等金融企业天然高杠杆，不适用非金融企业 60%/70% 资产负债率警戒线
    debt = ind.get("debt_ratio")
    if debt is not None and not is_financial:
        if debt > 70:
            add("high", "偿债能力", "资产负债率偏高", f"资产负债率为 {debt:.2f}%，超过 70% 警戒线，财务杠杆较高，偿债压力较大。")
        elif debt > 60:
            add("medium", "偿债能力", "资产负债率较高", f"资产负债率为 {debt:.2f}%，高于 60%，需关注债务结构。")

    if not is_financial:
        cr = ind.get("current_ratio")
        if cr is not None and cr < 1:
            add("high", "偿债能力", "短期偿债能力不足", f"流动比率为 {cr:.2f}，低于 1，流动资产不足以覆盖流动负债。")
        qr = ind.get("quick_ratio")
        if qr is not None and qr < 0.5:
            add("medium", "偿债能力", "速动比率偏低", f"速动比率为 {qr:.2f}，扣除存货后的变现能力较弱。")

        ic = ind.get("interest_coverage")
        if ic is not None and ic < 2.0:
            add("high" if ic < 1.0 else "medium", "偿债能力", "利息保障倍数偏低", f"利息保障倍数为 {ic:.2f} 倍（低于 2 倍安全线），盈利对债务利息的覆盖能力偏弱。")

    np_ = cur.get("net_profit")
    if np_ is not None and np_ < 0:
        add("high", "盈利能力", "本期出现亏损", f"本期净利润为 {np_ / 1e8:.2f} {u_yi}。")
    npg = ind.get("net_profit_growth")
    if npg is not None and npg < -30:
        add("high", "盈利能力", "净利润大幅下滑", f"净利润同比下降 {abs(npg):.2f}%。")

    # 少数股东损益占比过高预警（防“明股实债”/归母利润被稀释）
    pnp = cur.get("parent_net_profit")
    if np_ is not None and np_ > 0 and pnp is not None and (pnp / np_) < 0.65:
        minority_pct = (1 - pnp / np_) * 100
        add("medium", "盈利质量", "少数股东损益占比偏高", f"少数股东损益占合并净利润达 {minority_pct:.1f}%（归母净利占比 {pnp / np_ * 100:.1f}%），需关注利润归属结构与合作项目权益划分。")

    gm_now = ind.get("gross_margin")
    rev_p = prev.get("revenue") if prev.get("revenue") is not None else prev.get("total_revenue")
    cost_p = prev.get("operating_cost")
    if not is_financial and gm_now is not None and rev_p is not None and rev_p > 0 and cost_p is not None:
        gm_prev = (rev_p - cost_p) / rev_p * 100
        if gm_prev - gm_now > 5:
            add("medium", "盈利能力", "毛利率明显下降", f"毛利率由 {gm_prev:.2f}% 降至 {gm_now:.2f}%，产品竞争力或成本控制可能承压。")

    rg = ind.get("revenue_growth")
    if rg is not None and rg < 0:
        add("medium" if rg > -20 else "high", "成长能力", "营业收入下降", f"营业收入同比下降 {abs(rg):.2f}%。")

    ocf = cur.get("operating_cash_flow")
    if ocf is not None and ocf < 0:
        add("high", "现金流量", "经营现金流为负", f"经营活动现金流量净额为 {ocf / 1e8:.2f} {u_yi}，主营业务未能产生正向现金流。")
    ctp = ind.get("cash_to_profit")
    if not is_financial and ctp is not None and np_ is not None and np_ > 0 and ocf is not None and ocf >= 0 and ctp < 0.5:
        add("medium", "现金流量", "盈利质量偏低", f"净利润现金含量为 {ctp:.2f}，利润中现金回款比例较低。")

    capex = cur.get("capex")
    if not is_financial and ocf is not None and ocf > 0 and capex is not None and capex > ocf * 1.5:
        fcf_yi = (ocf - capex) / 1e8
        add("medium", "现金流量", "资本开支高企致自由现金流为负", f"购建长期资产支出（{capex / 1e8:.2f} {u_yi}）超过经营现金流 1.5 倍，自由现金流为 {fcf_yi:.2f} {u_yi}，需关注扩产资金压力。")

    if not is_financial and rg is not None:
        cur_rev = cur.get("revenue") if cur.get("revenue") is not None else cur.get("total_revenue")
        cur_ta = cur.get("total_assets")
        arg = _g(cur, prev, "accounts_receivable")
        if arg is not None and arg - rg > 20 and cur_rev is not None and cur_rev > 0 and (cur.get("accounts_receivable") or 0) > 0.05 * cur_rev:
            add("medium", "营运能力", "应收账款增速显著快于收入", f"应收账款增长 {arg:.2f}%，营业收入增长 {rg:.2f}%，需警惕回款风险。")
        ivg = _g(cur, prev, "inventory")
        if ivg is not None and ivg - rg > 20 and cur_ta is not None and cur_ta > 0 and (cur.get("inventory") or 0) > 0.05 * cur_ta:
            add("medium", "营运能力", "存货增速显著快于收入", f"存货增长 {ivg:.2f}%，营业收入增长 {rg:.2f}%，存在存货积压或跌价风险。")

    order = {"high": 0, "medium": 1, "low": 2}
    risks.sort(key=lambda r: order[r["level"]])
    return risks
