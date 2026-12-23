"""财务指标体系：偿债能力、盈利能力、营运能力、成长能力、现金流量五大类共 23 项指标。

输入为两期数据：cur（本期）与 prev（上期），均为 {科目key: 金额(元)} 字典。
"""
from typing import Callable, Dict, List, NamedTuple, Optional

Values = Dict[str, Optional[float]]

CATEGORIES = {
    "solvency": "偿债能力",
    "profitability": "盈利能力",
    "operation": "营运能力",
    "growth": "成长能力",
    "cashflow": "现金流量",
}


# ---------------------------------------------------------------------------
# 基础运算（任一输入缺失则返回 None）
# ---------------------------------------------------------------------------
def _div(a: Optional[float], b: Optional[float]) -> Optional[float]:
    if a is None or b is None or b == 0:
        return None
    return a / b


def _pct(x: Optional[float]) -> Optional[float]:
    return None if x is None else x * 100


def _avg(cur: Values, prev: Values, key: str) -> Optional[float]:
    c, p = cur.get(key), prev.get(key)
    if c is None:
        return None
    return c if p is None else (c + p) / 2


def _growth(cur: Values, prev: Values, key: str) -> Optional[float]:
    c, p = cur.get(key), prev.get(key)
    if c is None or p is None or p == 0:
        return None
    return (c - p) / abs(p) * 100


def _revenue(v: Values) -> Optional[float]:
    return v.get("revenue") if v.get("revenue") is not None else v.get("total_revenue")


def _sum_present(v: Values, keys: List[str]) -> Optional[float]:
    vals = [v.get(k) for k in keys if v.get(k) is not None]
    return sum(vals) if vals else None


# ---------------------------------------------------------------------------
# 指标定义
# ---------------------------------------------------------------------------
class Indicator(NamedTuple):
    key: str
    name: str
    category: str
    unit: str
    formula: str
    func: Callable[[Values, Values], Optional[float]]
    uses_prev: bool = False  # 是否依赖上期数据（平均值 / 增长率）


def _quick_ratio(c: Values, p: Values):
    if c.get("current_assets") is None:
        return None
    return _div(c["current_assets"] - (c.get("inventory") or 0), c.get("current_liabilities"))


def _gross_margin(c: Values, p: Values):
    rev = _revenue(c)
    if rev is None or c.get("operating_cost") is None:
        return None
    return _pct(_div(rev - c["operating_cost"], rev))


def _roe(c: Values, p: Values):
    if c.get("parent_net_profit") is not None and c.get("parent_equity") is not None:
        return _pct(_div(c["parent_net_profit"], _avg(c, p, "parent_equity")))
    return _pct(_div(c.get("net_profit"), _avg(c, p, "total_equity")))


def _free_cash_flow(c: Values, p: Values):
    ocf = c.get("operating_cash_flow")
    if ocf is None:
        return None
    return (ocf - (c.get("capex") or 0)) / 1e8  # 亿元


INDICATORS: List[Indicator] = [
    # 偿债能力
    Indicator("current_ratio", "流动比率", "solvency", "倍", "流动资产合计 / 流动负债合计",
              lambda c, p: _div(c.get("current_assets"), c.get("current_liabilities"))),
    Indicator("quick_ratio", "速动比率", "solvency", "倍", "(流动资产合计 - 存货) / 流动负债合计", _quick_ratio),
    Indicator("cash_ratio", "现金比率", "solvency", "倍", "货币资金 / 流动负债合计",
              lambda c, p: _div(c.get("cash"), c.get("current_liabilities"))),
    Indicator("debt_ratio", "资产负债率", "solvency", "%", "负债合计 / 资产总计 × 100%",
              lambda c, p: _pct(_div(c.get("total_liabilities"), c.get("total_assets")))),
    Indicator("equity_multiplier", "产权比率", "solvency", "倍", "负债合计 / 所有者权益合计",
              lambda c, p: _div(c.get("total_liabilities"), c.get("total_equity"))),
    # 盈利能力
    Indicator("gross_margin", "毛利率", "profitability", "%", "(营业收入 - 营业成本) / 营业收入 × 100%", _gross_margin),
    Indicator("net_margin", "销售净利率", "profitability", "%", "净利润 / 营业收入 × 100%",
              lambda c, p: _pct(_div(c.get("net_profit"), _revenue(c)))),
    Indicator("operating_margin", "营业利润率", "profitability", "%", "营业利润 / 营业收入 × 100%",
              lambda c, p: _pct(_div(c.get("operating_profit"), _revenue(c)))),
    Indicator("roe", "净资产收益率(ROE)", "profitability", "%", "归母净利润 / 平均归母净资产 × 100%", _roe, True),
    Indicator("roa", "总资产收益率(ROA)", "profitability", "%", "净利润 / 平均资产总计 × 100%",
              lambda c, p: _pct(_div(c.get("net_profit"), _avg(c, p, "total_assets"))), True),
    Indicator("expense_ratio", "期间费用率", "profitability", "%", "(销售+管理+研发+财务费用) / 营业收入 × 100%",
              lambda c, p: _pct(_div(_sum_present(c, ["selling_expense", "admin_expense", "rd_expense", "finance_expense"]), _revenue(c)))),
    # 营运能力
    Indicator("total_asset_turnover", "总资产周转率", "operation", "次", "营业收入 / 平均资产总计",
              lambda c, p: _div(_revenue(c), _avg(c, p, "total_assets")), True),
    Indicator("inventory_turnover", "存货周转率", "operation", "次", "营业成本 / 平均存货",
              lambda c, p: _div(c.get("operating_cost"), _avg(c, p, "inventory")), True),
    Indicator("receivable_turnover", "应收账款周转率", "operation", "次", "营业收入 / 平均应收账款",
              lambda c, p: _div(_revenue(c), _avg(c, p, "accounts_receivable")), True),
    Indicator("current_asset_turnover", "流动资产周转率", "operation", "次", "营业收入 / 平均流动资产",
              lambda c, p: _div(_revenue(c), _avg(c, p, "current_assets")), True),
    # 成长能力
    Indicator("revenue_growth", "营业收入增长率", "growth", "%", "(本期营业收入 - 上期) / |上期| × 100%",
              lambda c, p: _growth({"r": _revenue(c)}, {"r": _revenue(p)}, "r"), True),
    Indicator("net_profit_growth", "净利润增长率", "growth", "%", "(本期净利润 - 上期) / |上期| × 100%",
              lambda c, p: _growth(c, p, "net_profit"), True),
    Indicator("total_assets_growth", "总资产增长率", "growth", "%", "(期末资产总计 - 期初) / |期初| × 100%",
              lambda c, p: _growth(c, p, "total_assets"), True),
    Indicator("equity_growth", "净资产增长率", "growth", "%", "(期末所有者权益 - 期初) / |期初| × 100%",
              lambda c, p: _growth(c, p, "total_equity"), True),
    # 现金流量
    Indicator("cash_to_profit", "净利润现金含量", "cashflow", "倍", "经营活动现金流量净额 / 净利润",
              lambda c, p: _div(c.get("operating_cash_flow"), c.get("net_profit"))),
    Indicator("cash_flow_ratio", "现金流量比率", "cashflow", "倍", "经营活动现金流量净额 / 流动负债合计",
              lambda c, p: _div(c.get("operating_cash_flow"), c.get("current_liabilities"))),
    Indicator("sales_cash_ratio", "营业收入现金比率", "cashflow", "%", "经营活动现金流量净额 / 营业收入 × 100%",
              lambda c, p: _pct(_div(c.get("operating_cash_flow"), _revenue(c)))),
    Indicator("free_cash_flow", "自由现金流", "cashflow", "亿元", "经营活动现金流量净额 - 购建长期资产支付的现金", _free_cash_flow),
]

INDICATOR_BY_KEY = {i.key: i for i in INDICATORS}


def _safe(func, c, p):
    try:
        v = func(c, p)
    except (TypeError, ZeroDivisionError):
        return None
    return None if v is None else round(float(v), 4)


def compute_indicators(cur: Values, prev: Optional[Values] = None) -> Dict[str, Optional[float]]:
    prev = prev or {}
    return {ind.key: _safe(ind.func, cur, prev) for ind in INDICATORS}


def build_indicator_table(cur: Values, prev: Values) -> List[dict]:
    """生成本期与上期的指标对比表（上期中依赖更早数据的指标按可得数据计算）。"""
    now = compute_indicators(cur, prev)
    before = compute_indicators(prev, {})
    rows = []
    for ind in INDICATORS:
        rows.append({
            "key": ind.key,
            "name": ind.name,
            "category": ind.category,
            "category_name": CATEGORIES[ind.category],
            "unit": ind.unit,
            "formula": ind.formula,
            "value": now[ind.key],
            "previous": None if ind.category == "growth" else before[ind.key],
        })
    return rows


# ---------------------------------------------------------------------------
# 五维能力评分（0~100），用于雷达图
# ---------------------------------------------------------------------------
def _scale(x: Optional[float], lo: float, hi: float) -> Optional[float]:
    if x is None:
        return None
    return max(0.0, min(100.0, (x - lo) / (hi - lo) * 100))


def compute_scores(ind: Dict[str, Optional[float]]) -> Dict[str, Optional[float]]:
    def mean(vals):
        vals = [v for v in vals if v is not None]
        return round(sum(vals) / len(vals), 1) if vals else None

    debt = ind.get("debt_ratio")
    return {
        "solvency": mean([_scale(ind.get("current_ratio"), 0.5, 2.5), _scale(None if debt is None else -debt, -90, -30)]),
        "profitability": mean([_scale(ind.get("roe"), 0, 25), _scale(ind.get("net_margin"), 0, 30)]),
        "operation": mean([_scale(ind.get("total_asset_turnover"), 0.2, 1.5), _scale(ind.get("current_asset_turnover"), 0.3, 3)]),
        "growth": mean([_scale(ind.get("revenue_growth"), -20, 30), _scale(ind.get("net_profit_growth"), -30, 40)]),
        "cashflow": mean([_scale(ind.get("cash_to_profit"), 0, 1.5), _scale(ind.get("sales_cash_ratio"), -5, 25)]),
    }
