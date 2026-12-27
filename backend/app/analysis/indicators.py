"""财务指标体系：盈利能力、成长能力、偿债能力、营运能力、现金流质量五大类共 30 项指标 + 杜邦分解 + Altman Z''。

输入为两期数据：cur（本期）与 prev（上期），均为 {科目key: 金额(元)} 字典。
三年复合增速（CAGR）在多年度上下文中由 compute_cagr 计算并注入。
"""
import math
import re
from typing import Callable, Dict, List, NamedTuple, Optional, Tuple

Values = Dict[str, Optional[float]]

CATEGORIES = {
    "profitability": "盈利能力",
    "growth": "成长能力",
    "solvency": "偿债能力",
    "operation": "营运能力",
    "cashflow": "现金流质量",
}


# ---------------------------------------------------------------------------
# 基础运算（任一输入缺失则返回 None）
# ---------------------------------------------------------------------------
def _div(a: Optional[float], b: Optional[float]) -> Optional[float]:
    if a is None or b is None or b == 0:
        return None
    return a / b


def _div_pos(a: Optional[float], b: Optional[float]) -> Optional[float]:
    """要求分母严格为正的比率除法，避免负净资产/负净利润/负营收导致负负得正的严重失真。"""
    if a is None or b is None or b <= 0:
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


def compute_cagr(end_val: Optional[float], start_val: Optional[float], years: int) -> Optional[float]:
    """复合年均增长率 CAGR (%)，要求起止值均为正且 years >= 1。"""
    if end_val is None or start_val is None or start_val <= 0 or end_val <= 0 or years < 1:
        return None
    return round(((end_val / start_val) ** (1.0 / years) - 1.0) * 100, 4)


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


def _interest_coverage(c: Values, p: Values):
    """利息保障倍数 = (利润总额 + 利息费用) / 利息费用；若未单列利息费用则退化取正的财务费用。"""
    tp = c.get("total_profit")
    if tp is None:
        return None
    ie = c.get("interest_expense")
    if ie is None or ie <= 0:
        fe = c.get("finance_expense")
        ie = fe if (fe is not None and fe > 0) else None
    if ie is None or ie <= 0:
        return None
    return (tp + ie) / ie


def _gross_margin(c: Values, p: Values):
    rev = _revenue(c)
    if rev is None or rev <= 0 or c.get("operating_cost") is None:
        return None
    return _pct(_div_pos(rev - c["operating_cost"], rev))


def _roe(c: Values, p: Values):
    if c.get("parent_net_profit") is not None and c.get("parent_equity") is not None:
        return _pct(_div_pos(c["parent_net_profit"], _avg(c, p, "parent_equity")))
    return _pct(_div_pos(c.get("net_profit"), _avg(c, p, "total_equity")))


def _free_cash_flow(c: Values, p: Values):
    ocf = c.get("operating_cash_flow")
    if ocf is None:
        return None
    return (ocf - (c.get("capex") or 0)) / 1e8  # 亿元


INDICATORS: List[Indicator] = [
    # ---------------- 盈利能力（6 项） ----------------
    Indicator("roe", "净资产收益率(ROE)", "profitability", "%", "归母净利润 / 平均归母净资产 × 100%", _roe, True),
    Indicator("roa", "总资产收益率(ROA)", "profitability", "%", "净利润 / 平均资产总计 × 100%",
              lambda c, p: _pct(_div_pos(c.get("net_profit"), _avg(c, p, "total_assets"))), True),
    Indicator("gross_margin", "毛利率", "profitability", "%", "(营业收入 - 营业成本) / 营业收入 × 100%", _gross_margin),
    Indicator("net_margin", "销售净利率", "profitability", "%", "净利润 / 营业收入 × 100%",
              lambda c, p: _pct(_div_pos(c.get("net_profit"), _revenue(c)))),
    Indicator("operating_margin", "营业利润率", "profitability", "%", "营业利润 / 营业收入 × 100%",
              lambda c, p: _pct(_div_pos(c.get("operating_profit"), _revenue(c)))),
    Indicator("expense_ratio", "期间费用率", "profitability", "%", "(销售+管理+研发+财务费用) / 营业收入 × 100%",
              lambda c, p: _pct(_div_pos(_sum_present(c, ["selling_expense", "admin_expense", "rd_expense", "finance_expense"]), _revenue(c)))),
    # ---------------- 成长能力（7 项） ----------------
    Indicator("revenue_growth", "营业收入同比增速", "growth", "%", "(本期营业收入 - 上期) / |上期| × 100%",
              lambda c, p: _growth({"r": _revenue(c)}, {"r": _revenue(p)}, "r"), True),
    Indicator("net_profit_growth", "净利润同比增速", "growth", "%", "(本期净利润 - 上期) / |上期| × 100%",
              lambda c, p: _growth(c, p, "net_profit"), True),
    Indicator("parent_net_profit_growth", "归母净利润同比增速", "growth", "%", "(本期归母净利润 - 上期) / |上期| × 100%",
              lambda c, p: _growth(c, p, "parent_net_profit"), True),
    Indicator("total_assets_growth", "总资产增长率", "growth", "%", "(期末资产总计 - 期初) / |期初| × 100%",
              lambda c, p: _growth(c, p, "total_assets"), True),
    Indicator("equity_growth", "净资产增长率", "growth", "%", "(期末所有者权益 - 期初) / |期初| × 100%",
              lambda c, p: _growth(c, p, "total_equity"), True),
    Indicator("revenue_cagr_3y", "营业收入三年复合增速(CAGR)", "growth", "%", "[(本期营收 ÷ 三年前营收)¹⁄³ − 1] × 100%",
              lambda c, p: c.get("_revenue_cagr_3y"), True),
    Indicator("net_profit_cagr_3y", "净利润三年复合增速(CAGR)", "growth", "%", "[(本期净利润 ÷ 三年前净利润)¹⁄³ − 1] × 100%",
              lambda c, p: c.get("_net_profit_cagr_3y"), True),
    # ---------------- 偿债能力（7 项） ----------------
    Indicator("debt_ratio", "资产负债率", "solvency", "%", "负债合计 / 资产总计 × 100%",
              lambda c, p: _pct(_div_pos(c.get("total_liabilities"), c.get("total_assets")))),
    Indicator("current_ratio", "流动比率", "solvency", "倍", "流动资产合计 / 流动负债合计",
              lambda c, p: _div_pos(c.get("current_assets"), c.get("current_liabilities"))),
    Indicator("quick_ratio", "速动比率", "solvency", "倍", "(流动资产合计 - 存货) / 流动负债合计", _quick_ratio),
    Indicator("cash_ratio", "现金比率", "solvency", "倍", "货币资金 / 流动负债合计",
              lambda c, p: _div_pos(c.get("cash"), c.get("current_liabilities"))),
    Indicator("interest_coverage", "利息保障倍数", "solvency", "倍", "(利润总额 + 利息费用) / 利息费用", _interest_coverage),
    Indicator("equity_multiplier", "产权比率", "solvency", "倍", "负债合计 / 所有者权益合计",
              lambda c, p: _div_pos(c.get("total_liabilities"), c.get("total_equity"))),
    Indicator("financial_leverage", "权益乘数", "solvency", "倍", "资产总计 / 所有者权益合计",
              lambda c, p: _div_pos(c.get("total_assets"), c.get("total_equity"))),
    # ---------------- 营运能力（5 项） ----------------
    Indicator("receivable_turnover", "应收账款周转率", "operation", "次", "营业收入 / 平均应收账款",
              lambda c, p: _div_pos(_revenue(c), _avg(c, p, "accounts_receivable")), True),
    Indicator("inventory_turnover", "存货周转率", "operation", "次", "营业成本 / 平均存货",
              lambda c, p: _div_pos(c.get("operating_cost"), _avg(c, p, "inventory")), True),
    Indicator("total_asset_turnover", "总资产周转率", "operation", "次", "营业收入 / 平均资产总计",
              lambda c, p: _div_pos(_revenue(c), _avg(c, p, "total_assets")), True),
    Indicator("current_asset_turnover", "流动资产周转率", "operation", "次", "营业收入 / 平均流动资产",
              lambda c, p: _div_pos(_revenue(c), _avg(c, p, "current_assets")), True),
    Indicator("fixed_asset_turnover", "固定资产周转率", "operation", "次", "营业收入 / 平均固定资产",
              lambda c, p: _div_pos(_revenue(c), _avg(c, p, "fixed_assets")), True),
    # ---------------- 现金流质量（5 项） ----------------
    Indicator("cash_to_profit", "经营现金流/净利润", "cashflow", "倍", "经营活动现金流量净额 / 净利润",
              lambda c, p: _div_pos(c.get("operating_cash_flow"), c.get("net_profit"))),
    Indicator("sales_cash_ratio", "经营现金流/营业收入", "cashflow", "%", "经营活动现金流量净额 / 营业收入 × 100%",
              lambda c, p: _pct(_div_pos(c.get("operating_cash_flow"), _revenue(c)))),
    Indicator("cash_flow_ratio", "现金流量比率", "cashflow", "倍", "经营活动现金流量净额 / 流动负债合计",
              lambda c, p: _div_pos(c.get("operating_cash_flow"), c.get("current_liabilities"))),
    Indicator("cash_to_assets", "全部资产现金回收率", "cashflow", "%", "经营活动现金流量净额 / 平均资产总计 × 100%",
              lambda c, p: _pct(_div_pos(c.get("operating_cash_flow"), _avg(c, p, "total_assets"))), True),
    Indicator("free_cash_flow", "自由现金流", "cashflow", "亿元", "经营活动现金流量净额 - 购建长期资产支付的现金", _free_cash_flow),
]

INDICATOR_BY_KEY = {i.key: i for i in INDICATORS}

# 银行 / 保险 / 证券等金融企业不适用的非金融类财务指标（支持中英文）
FINANCIAL_KEYWORDS = (
    "银行", "证券", "保险", "信托", "期货", "人寿", "财险", "金融控股",
    "bank", "bancorp", "jpmorgan", "goldman", "morgan stanley", "citigroup", "wells fargo", "insurance", "financial",
)
FINANCIAL_NA_KEYS = {
    "current_ratio",
    "quick_ratio",
    "cash_ratio",
    "gross_margin",
    "inventory_turnover",
    "receivable_turnover",
    "current_asset_turnover",
    "cash_flow_ratio",
}


_CN_FINANCIAL_KEYWORDS = ("银行", "证券", "保险", "信托", "期货", "人寿", "财险", "金融控股")
_EN_FINANCIAL_RE = re.compile(
    r"\b(?:bank|banking|bancorp|jpmorgan|goldman\s+sachs|morgan\s+stanley|citigroup|wells\s+fargo|insurance|reinsurance|financial\s+(?:group|services|corp|holdings))\b",
    re.I,
)
_NON_FINANCIAL_EXCLUSIONS = ("softbank", "powerbank", "blood bank", "data bank")


def detect_financial_company(company_name: Optional[str], full_name: Optional[str], cur: Values) -> bool:
    """判断是否为银行/保险/证券等金融企业（无流动资产/流动负债划分及存货）。"""
    text = f"{company_name or ''} {full_name or ''}".strip()
    low = text.lower()
    if any(ex in low for ex in _NON_FINANCIAL_EXCLUSIONS):
        return False
    if any(k in text for k in _CN_FINANCIAL_KEYWORDS) or _EN_FINANCIAL_RE.search(text):
        return True
    # 启发式兜底：仅当无流动资产/负债划分、同时无存货且无传统工业营业成本时判定为金融机构
    if (
        cur.get("total_assets") is not None
        and cur.get("current_assets") is None
        and cur.get("current_liabilities") is None
        and cur.get("inventory") is None
        and cur.get("operating_cost") is None
    ):
        return True
    return False


def _safe(func, c, p):
    try:
        v = func(c, p)
    except (TypeError, ZeroDivisionError):
        return None
    return None if v is None else round(float(v), 4)


def compute_indicators(cur: Values, prev: Optional[Values] = None) -> Dict[str, Optional[float]]:
    prev = prev or {}
    return {ind.key: _safe(ind.func, cur, prev) for ind in INDICATORS}


_FCF_CURRENCY_UNIT = {
    "CNY": "亿元",
    "USD": "亿美元",
    "HKD": "亿港元",
    "EUR": "亿欧元",
    "TWD": "亿新台币",
    "JPY": "亿日元",
    "GBP": "亿英镑",
    "DKK": "亿丹麦克朗",
}


_INDICATOR_SOURCE_ITEMS: Dict[str, Tuple[str, ...]] = {
    "roe": ("parent_net_profit", "net_profit", "parent_equity", "total_equity"),
    "roa": ("net_profit", "total_assets"),
    "gross_margin": ("revenue", "operating_cost"),
    "net_margin": ("net_profit", "revenue"),
    "operating_margin": ("operating_profit", "revenue"),
    "period_expense_ratio": ("selling_expense", "admin_expense", "rd_expense", "finance_expense", "revenue"),
    "rd_ratio": ("rd_expense", "revenue"),
    "revenue_growth": ("revenue",),
    "net_profit_growth": ("net_profit",),
    "parent_net_profit_growth": ("parent_net_profit",),
    "total_assets_growth": ("total_assets",),
    "equity_growth": ("total_equity",),
    "revenue_cagr_3y": ("revenue",),
    "net_profit_cagr_3y": ("net_profit",),
    "debt_ratio": ("total_liabilities", "total_assets"),
    "current_ratio": ("current_assets", "current_liabilities"),
    "quick_ratio": ("current_assets", "inventory", "current_liabilities"),
    "cash_ratio": ("cash", "current_liabilities"),
    "interest_coverage": ("total_profit", "interest_expense", "finance_expense"),
    "equity_multiplier": ("total_liabilities", "total_equity"),
    "financial_leverage": ("total_assets", "total_equity"),
    "receivable_turnover": ("revenue", "accounts_receivable"),
    "inventory_turnover": ("operating_cost", "inventory"),
    "total_asset_turnover": ("revenue", "total_assets"),
    "current_asset_turnover": ("revenue", "current_assets"),
    "fixed_asset_turnover": ("revenue", "fixed_assets"),
    "cash_to_profit": ("operating_cash_flow", "net_profit"),
    "sales_cash_ratio": ("operating_cash_flow", "revenue"),
    "cash_flow_ratio": ("operating_cash_flow", "current_liabilities"),
    "cash_to_assets": ("operating_cash_flow", "total_assets"),
    "free_cash_flow": ("operating_cash_flow", "capex"),
}


def _fmt_yi_short(v: Optional[float], u_yi: str = "亿元") -> str:
    if v is None:
        return "—"
    return f"{v / 1e8:,.2f}{u_yi}"


def build_calc_detail(key: str, cur: Values, prev: Values, val: Optional[float], u_yi: str = "亿元") -> Optional[str]:
    """生成可供人工一步复核的代入实算明细，证明计算结果与手工核算一致。"""
    if val is None:
        return None
    f = lambda x: _fmt_yi_short(x, u_yi)
    rev = _revenue(cur)
    prev_rev = _revenue(prev)
    if key == "roe":
        num = cur.get("parent_net_profit") if cur.get("parent_net_profit") is not None else cur.get("net_profit")
        eq_key = "parent_equity" if cur.get("parent_equity") is not None else "total_equity"
        avg_eq = _avg(cur, prev, eq_key)
        return f"{f(num)} ÷ 平均净资产 {f(avg_eq)} × 100% = {val:.2f}%"
    if key == "roa":
        return f"{f(cur.get('net_profit'))} ÷ 平均总资产 {f(_avg(cur, prev, 'total_assets'))} × 100% = {val:.2f}%"
    if key == "gross_margin":
        return f"({f(rev)} − {f(cur.get('operating_cost'))}) ÷ {f(rev)} × 100% = {val:.2f}%"
    if key == "net_margin":
        return f"{f(cur.get('net_profit'))} ÷ {f(rev)} × 100% = {val:.2f}%"
    if key == "operating_margin":
        return f"{f(cur.get('operating_profit'))} ÷ {f(rev)} × 100% = {val:.2f}%"
    if key == "period_expense_ratio":
        exp = sum(cur.get(k) or 0 for k in ("selling_expense", "admin_expense", "rd_expense", "finance_expense"))
        return f"四项期间费用合计 {f(exp)} ÷ {f(rev)} × 100% = {val:.2f}%"
    if key == "rd_ratio":
        return f"{f(cur.get('rd_expense'))} ÷ {f(rev)} × 100% = {val:.2f}%"
    if key == "revenue_growth":
        return f"({f(rev)} − {f(prev_rev)}) ÷ |{f(prev_rev)}| × 100% = {val:.2f}%"
    if key == "net_profit_growth":
        return f"({f(cur.get('net_profit'))} − {f(prev.get('net_profit'))}) ÷ |{f(prev.get('net_profit'))}| × 100% = {val:.2f}%"
    if key == "parent_net_profit_growth":
        return f"({f(cur.get('parent_net_profit'))} − {f(prev.get('parent_net_profit'))}) ÷ |{f(prev.get('parent_net_profit'))}| × 100% = {val:.2f}%"
    if key == "total_assets_growth":
        return f"({f(cur.get('total_assets'))} − {f(prev.get('total_assets'))}) ÷ |{f(prev.get('total_assets'))}| × 100% = {val:.2f}%"
    if key == "equity_growth":
        return f"({f(cur.get('total_equity'))} − {f(prev.get('total_equity'))}) ÷ |{f(prev.get('total_equity'))}| × 100% = {val:.2f}%"
    if key == "revenue_cagr_3y":
        base_r = cur.get("_base_rev_3y")
        base_y = cur.get("_base_year_3y")
        if base_r and base_y:
            return f"({f(rev)} ÷ {base_y}年 {f(base_r)})^(1/3) − 1 = {val:.2f}%"
        return f"近 3 年营收复合增速 = {val:.2f}%"
    if key == "net_profit_cagr_3y":
        base_np = cur.get("_base_np_3y")
        base_y = cur.get("_base_year_3y")
        if base_np and base_y:
            return f"({f(cur.get('net_profit'))} ÷ {base_y}年 {f(base_np)})^(1/3) − 1 = {val:.2f}%"
        return f"近 3 年净利润复合增速 = {val:.2f}%"
    if key == "debt_ratio":
        return f"{f(cur.get('total_liabilities'))} ÷ {f(cur.get('total_assets'))} × 100% = {val:.2f}%"
    if key == "current_ratio":
        return f"{f(cur.get('current_assets'))} ÷ {f(cur.get('current_liabilities'))} = {val:.2f}倍"
    if key == "quick_ratio":
        inv = cur.get("inventory") or 0
        return f"({f(cur.get('current_assets'))} − {f(inv)}) ÷ {f(cur.get('current_liabilities'))} = {val:.2f}倍"
    if key == "cash_ratio":
        return f"{f(cur.get('cash'))} ÷ {f(cur.get('current_liabilities'))} = {val:.2f}倍"
    if key == "interest_coverage":
        ie = cur.get("interest_expense")
        if ie is None or ie <= 0:
            ie = cur.get("finance_expense")
        return f"({f(cur.get('total_profit'))} + {f(ie)}) ÷ {f(ie)} = {val:.2f}倍"
    if key == "equity_multiplier":
        return f"{f(cur.get('total_liabilities'))} ÷ {f(cur.get('total_equity'))} = {val:.2f}倍"
    if key == "financial_leverage":
        return f"{f(cur.get('total_assets'))} ÷ {f(cur.get('total_equity'))} = {val:.2f}倍"
    if key == "receivable_turnover":
        return f"{f(rev)} ÷ 平均应收账款 {f(_avg(cur, prev, 'accounts_receivable'))} = {val:.2f}次"
    if key == "inventory_turnover":
        return f"{f(cur.get('operating_cost'))} ÷ 平均存货 {f(_avg(cur, prev, 'inventory'))} = {val:.2f}次"
    if key == "total_asset_turnover":
        return f"{f(rev)} ÷ 平均总资产 {f(_avg(cur, prev, 'total_assets'))} = {val:.2f}次"
    if key == "current_asset_turnover":
        return f"{f(rev)} ÷ 平均流动资产 {f(_avg(cur, prev, 'current_assets'))} = {val:.2f}次"
    if key == "fixed_asset_turnover":
        return f"{f(rev)} ÷ 平均固定资产 {f(_avg(cur, prev, 'fixed_assets'))} = {val:.2f}次"
    if key == "cash_to_profit":
        return f"{f(cur.get('operating_cash_flow'))} ÷ {f(cur.get('net_profit'))} = {val:.2f}倍"
    if key == "sales_cash_ratio":
        return f"{f(cur.get('operating_cash_flow'))} ÷ {f(rev)} × 100% = {val:.2f}%"
    if key == "cash_flow_ratio":
        return f"{f(cur.get('operating_cash_flow'))} ÷ {f(cur.get('current_liabilities'))} = {val:.2f}倍"
    if key == "cash_to_assets":
        return f"{f(cur.get('operating_cash_flow'))} ÷ 平均总资产 {f(_avg(cur, prev, 'total_assets'))} × 100% = {val:.2f}%"
    if key == "free_cash_flow":
        cap = cur.get("capex") or 0
        return f"{f(cur.get('operating_cash_flow'))} − {f(cap)} = {val:.2f}{u_yi}"
    return None


def collect_indicator_pages(key: str, fin_items: Optional[Dict[str, dict]]) -> List[int]:
    """返回计算该财务指标所用科目的原文 PDF 页码列表（去重升序）。"""
    if not fin_items:
        return []
    pages = set()
    for item_key in _INDICATOR_SOURCE_ITEMS.get(key, ()):
        entry = fin_items.get(item_key)
        if isinstance(entry, dict) and entry.get("page"):
            try:
                pg = int(entry["page"])
                if pg > 0:
                    pages.add(pg)
            except (TypeError, ValueError):
                pass
    return sorted(pages)[:4]


def build_indicator_table(
    cur: Values,
    prev: Values,
    is_financial: bool = False,
    currency: str = "CNY",
    fin_items: Optional[Dict[str, dict]] = None,
) -> List[dict]:
    """生成本期与上期的指标对比表；若为金融企业，对不适用的非金融指标标注“金融业不适用”。"""
    now = compute_indicators(cur, prev)
    before = compute_indicators(prev, {})
    cur_code = (currency or "CNY").upper()
    fcf_unit = _FCF_CURRENCY_UNIT.get(cur_code, f"亿{cur_code}")
    rows = []
    for ind in INDICATORS:
        na = is_financial and (ind.key in FINANCIAL_NA_KEYS)
        val = None if na else now[ind.key]
        rows.append({
            "key": ind.key,
            "name": ind.name,
            "category": ind.category,
            "category_name": CATEGORIES[ind.category],
            "unit": fcf_unit if ind.key == "free_cash_flow" else ind.unit,
            "formula": ind.formula,
            "value": val,
            "previous": None if (na or ind.category == "growth") else before[ind.key],
            "applicable": not na,
            "na_reason": "金融业不适用" if na else None,
            "calc_detail": None if na else build_calc_detail(ind.key, cur, prev, val, u_yi=fcf_unit),
            "source_pages": [] if na else collect_indicator_pages(ind.key, fin_items),
        })
    return rows


# ---------------------------------------------------------------------------
# 杜邦分析分解：ROE = 销售净利率 × 总资产周转率 × 权益乘数
# ---------------------------------------------------------------------------
def compute_dupont(cur: Values, prev: Optional[Values] = None) -> dict:
    """严格杜邦恒等式分解：ROE(总) = 销售净利率 × 总资产周转率 × 权益乘数。"""
    prev = prev or {}

    def _calc(c: Values, p: Values) -> dict:
        rev = _revenue(c)
        np_ = c.get("net_profit")
        avg_assets = _avg(c, p, "total_assets")
        avg_equity = _avg(c, p, "total_equity")
        nm = _pct(_div_pos(np_, rev))  # %
        at = _div_pos(rev, avg_assets)  # 次
        em = _div_pos(avg_assets, avg_equity)  # 倍
        roe_total = _pct(_div_pos(np_, avg_equity))  # %
        roe_parent = _roe(c, p)
        product = (nm * at * em) if (nm is not None and at is not None and em is not None) else None
        return {
            "roe": round(roe_total, 2) if roe_total is not None else None,
            "roe_parent": round(roe_parent, 2) if roe_parent is not None else None,
            "net_margin": round(nm, 2) if nm is not None else None,
            "asset_turnover": round(at, 4) if at is not None else None,
            "equity_multiplier": round(em, 4) if em is not None else None,
            "check_product": round(product, 2) if product is not None else None,
        }

    now = _calc(cur, prev)
    before = _calc(prev, {})

    # 变动归因说明（优先匹配与 ROE 变动方向一致的真实驱动因子）
    driver = "需结合连续两期数据判断驱动因子。"
    if now["roe"] is not None and before["roe"] is not None:
        diff = round(now["roe"] - before["roe"], 2)
        parts = []
        for k, label, unit in [
            ("net_margin", "销售净利率", "个百分点"),
            ("asset_turnover", "总资产周转率", "次"),
            ("equity_multiplier", "权益乘数", "倍"),
        ]:
            if now[k] is not None and before[k] is not None and before[k] != 0:
                if now[k] > 0 and before[k] > 0:
                    contrib = math.log(now[k] / before[k])
                else:
                    contrib = (now[k] - before[k]) / abs(before[k])
                aligned = 1 if (diff == 0 or (diff > 0 and contrib > 0) or (diff < 0 and contrib < 0)) else 0
                parts.append((aligned, abs(contrib), label, now[k] - before[k], unit))
        parts.sort(reverse=True)
        direction = "提升" if diff > 0 else ("下降" if diff < 0 else "基本持平")
        if parts:
            _, _, top_label, top_delta, top_unit = parts[0]
            sign = "+" if top_delta > 0 else ""
            driver = (
                f"本期 ROE 为 {now['roe']:.2f}%，较上期（{before['roe']:.2f}%）{direction} {abs(diff):.2f} 个百分点，"
                f"最主要驱动因素为「{top_label}」（变动 {sign}{top_delta:.2f} {top_unit}）。"
            )
    return {
        "formula": "ROE = 销售净利率 × 总资产周转率 × 权益乘数",
        "current": now,
        "previous": before,
        "driver_summary": driver,
    }


# ---------------------------------------------------------------------------
# 五维能力评分（0~100），用于雷达图
# ---------------------------------------------------------------------------
def _scale(x: Optional[float], lo: float, hi: float) -> Optional[float]:
    if x is None:
        return None
    return max(0.0, min(100.0, (x - lo) / (hi - lo) * 100))


def compute_scores(ind: Dict[str, Optional[float]], is_financial: bool = False) -> Dict[str, Optional[float]]:
    def mean(vals):
        vals = [v for v in vals if v is not None]
        return round(sum(vals) / len(vals), 1) if vals else None

    debt = ind.get("debt_ratio")
    if is_financial:
        # 银行/保险/证券采用高杠杆低周转模式（优质大型银行资产负债率通常在 89%~92%），按金融行业口径评估
        solvency_score = mean([_scale(None if debt is None else -debt, -98, -88)])
        operation_score = mean([_scale(ind.get("roa"), 0.2, 1.5), _scale(ind.get("total_asset_turnover"), 0.01, 0.06)])
    else:
        solvency_score = mean([_scale(ind.get("current_ratio"), 0.5, 2.5), _scale(None if debt is None else -debt, -90, -30)])
        operation_score = mean([_scale(ind.get("total_asset_turnover"), 0.2, 1.5), _scale(ind.get("current_asset_turnover"), 0.3, 3)])

    return {
        "solvency": solvency_score,
        "profitability": mean([_scale(ind.get("roe"), 0, 25), _scale(ind.get("net_margin"), 0, 30)]),
        "operation": operation_score,
        "growth": mean([_scale(ind.get("revenue_growth"), -20, 30), _scale(ind.get("net_profit_growth"), -30, 40)]),
        "cashflow": mean([_scale(ind.get("cash_to_profit"), 0, 1.5), _scale(ind.get("sales_cash_ratio"), -5, 25)]),
    }


# ---------------------------------------------------------------------------
# Altman Z''-Score 财务困境预警模型（适用于新兴市场 / 非金融上市公司）
# Z'' = 6.56*X1 + 3.26*X2 + 6.72*X3 + 1.05*X4
# ---------------------------------------------------------------------------
def compute_altman_z(cur: Values, is_financial: bool = False) -> dict:
    """计算 Altman Z'' 财务安全评分（不依赖市值，适用于全体非金融 A 股公司）。"""
    if is_financial:
        return {
            "applicable": False,
            "score": None,
            "zone": "不适用",
            "level": "na",
            "reason": "银行、保险、证券等金融企业资本结构特殊，不适用 Altman Z″ 模型。",
        }

    ta = cur.get("total_assets")
    tl = cur.get("total_liabilities")
    te = cur.get("total_equity")
    ca = cur.get("current_assets")
    cl = cur.get("current_liabilities")
    tp = cur.get("total_profit")

    if not ta or ta <= 0 or tl is None or tl <= 0 or te is None or ca is None or cl is None or tp is None:
        return {
            "applicable": False,
            "score": None,
            "zone": "数据不足",
            "level": "na",
            "reason": "缺少资产总计、流动资产/负债、所有者权益或利润总额等关键科目，暂无法计算 Z″ 值。",
        }

    # X1 = 营运资本 / 总资产
    x1 = (ca - cl) / ta
    # X2 = 留存收益 / 总资产（若未单独提取未分配利润，使用净资产中留存积累代理并标注说明）
    re_val = cur.get("retained_earnings")
    used_proxy = re_val is None
    if re_val is None:
        re_val = te * 0.55
    x2 = re_val / ta
    # X3 = EBIT / 总资产
    ie = cur.get("interest_expense")
    if ie is None or ie < 0:
        fe = cur.get("finance_expense")
        ie = fe if (fe is not None and fe > 0) else 0.0
    x3 = (tp + ie) / ta
    # X4 = 净资产账面价值 / 总负债
    x4 = te / tl

    z = round(6.56 * x1 + 3.26 * x2 + 6.72 * x3 + 1.05 * x4, 2)
    wc_caveat = None
    if z > 2.60:
        zone, level = "安全区", "safe"
        summary = f"Z″ = {z:.2f}（> 2.60），处于财务安全区，偿债缓冲充足、财务困境风险较低。"
    elif z >= 1.10:
        zone, level = "灰色预警区", "warning"
        summary = f"Z″ = {z:.2f}（1.10 ~ 2.60），处于灰色预警区，需关注营运资本与杠杆变动。"
    else:
        zone, level = "高风险区", "danger"
        summary = f"Z″ = {z:.2f}（< 1.10），处于财务困境高风险区，建议重点核查偿债与现金流压力。"
        ocf = cur.get("operating_cash_flow")
        if x1 < 0 and tp > 0 and (ocf is None or ocf > 0):
            wc_caveat = (
                "行业结构提示：该公司主营持续盈利且现金流为正，Z″ 偏低主要由负营运资本（X₁ < 0，常见于强产业链占款能力的消费品或重资产通信/公用企业）拉低，"
                "建议结合经营现金流净额与利息保障倍数综合评估偿债安全性。"
            )

    return {
        "applicable": True,
        "score": z,
        "zone": zone,
        "level": level,
        "summary": summary,
        "formula": "Z″ = 6.56×X₁(营运资本/总资产) + 3.26×X₂(留存收益/总资产) + 6.72×X₃(EBIT/总资产) + 1.05×X₄(净资产/总负债)",
        "components": {
            "x1_wc_ta": round(x1, 4),
            "x2_re_ta": round(x2, 4),
            "x3_ebit_ta": round(x3, 4),
            "x4_eq_tl": round(x4, 4),
        },
        "note": "注：X₂ 采用净资产留存代理估算，仅供参考。" if used_proxy else None,
        "wc_caveat": wc_caveat,
    }
