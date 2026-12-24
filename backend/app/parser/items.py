"""需要提取的财务报表关键科目字典。

每个科目：key（英文标识）、name（显示名）、statement（所属报表）、aliases（不同公司财报中可能出现的写法，均为标准化后的名称）。
"""
from typing import Dict, List, NamedTuple


class FinancialItem(NamedTuple):
    key: str
    name: str
    statement: str  # balance | income | cashflow
    aliases: List[str]


STATEMENT_NAMES = {"balance": "资产负债表", "income": "利润表", "cashflow": "现金流量表"}

ITEMS: List[FinancialItem] = [
    # ---------------- 资产负债表 ----------------
    FinancialItem("cash", "货币资金", "balance", ["货币资金"]),
    FinancialItem("accounts_receivable", "应收账款", "balance", ["应收账款"]),
    FinancialItem("inventory", "存货", "balance", ["存货"]),
    FinancialItem("current_assets", "流动资产合计", "balance", ["流动资产合计"]),
    FinancialItem("fixed_assets", "固定资产", "balance", ["固定资产"]),
    FinancialItem("total_assets", "资产总计", "balance", ["资产总计", "资产合计", "资产总额"]),
    FinancialItem("short_term_loans", "短期借款", "balance", ["短期借款"]),
    FinancialItem("current_liabilities", "流动负债合计", "balance", ["流动负债合计"]),
    FinancialItem("non_current_liabilities", "非流动负债合计", "balance", ["非流动负债合计"]),
    FinancialItem("total_liabilities", "负债合计", "balance", ["负债合计", "负债总计"]),
    FinancialItem(
        "parent_equity",
        "归属于母公司所有者权益合计",
        "balance",
        ["归属于母公司所有者权益合计", "归属于母公司股东权益合计", "归属于母公司所有者权益", "归属于母公司股东权益"],
    ),
    FinancialItem("total_equity", "所有者权益合计", "balance", ["所有者权益合计", "股东权益合计"]),
    # ---------------- 利润表 ----------------
    FinancialItem("total_revenue", "营业总收入", "income", ["营业总收入"]),
    FinancialItem("revenue", "营业收入", "income", ["营业收入"]),
    FinancialItem("operating_cost", "营业成本", "income", ["营业成本"]),
    FinancialItem("selling_expense", "销售费用", "income", ["销售费用"]),
    FinancialItem("admin_expense", "管理费用", "income", ["管理费用"]),
    FinancialItem("rd_expense", "研发费用", "income", ["研发费用"]),
    FinancialItem("finance_expense", "财务费用", "income", ["财务费用"]),
    FinancialItem("interest_expense", "利息费用", "income", ["利息费用"]),
    FinancialItem("operating_profit", "营业利润", "income", ["营业利润"]),
    FinancialItem("total_profit", "利润总额", "income", ["利润总额"]),
    FinancialItem("income_tax", "所得税费用", "income", ["所得税费用", "所得税"]),
    FinancialItem("net_profit", "净利润", "income", ["净利润"]),
    FinancialItem(
        "parent_net_profit",
        "归属于母公司所有者的净利润",
        "income",
        ["归属于母公司所有者的净利润", "归属于母公司股东的净利润", "归属于母公司的净利润"],
    ),
    # ---------------- 现金流量表 ----------------
    FinancialItem("operating_cash_flow", "经营活动产生的现金流量净额", "cashflow", ["经营活动产生的现金流量净额"]),
    FinancialItem("investing_cash_flow", "投资活动产生的现金流量净额", "cashflow", ["投资活动产生的现金流量净额"]),
    FinancialItem("financing_cash_flow", "筹资活动产生的现金流量净额", "cashflow", ["筹资活动产生的现金流量净额"]),
    FinancialItem(
        "capex",
        "购建固定资产、无形资产和其他长期资产支付的现金",
        "cashflow",
        ["购建固定资产、无形资产和其他长期资产支付的现金", "购建固定资产、无形资产和其他长期资产所支付的现金"],
    ),
    FinancialItem(
        "cash_increase",
        "现金及现金等价物净增加额",
        "cashflow",
        ["现金及现金等价物净增加额", "现金及现金等价物净增加/额", "现金及现金等价物净/增加额"],
    ),
]

ITEM_BY_KEY: Dict[str, FinancialItem] = {i.key: i for i in ITEMS}

# 每张报表：别名 -> key
ALIAS_MAP: Dict[str, Dict[str, str]] = {}
for _item in ITEMS:
    for _alias in _item.aliases:
        ALIAS_MAP.setdefault(_item.statement, {})[_alias] = _item.key

# 用于验收准确率的核心科目（技术指标：关键科目提取准确率 ≥ 90%）
CORE_KEYS = [
    "cash", "accounts_receivable", "inventory", "current_assets", "total_assets",
    "current_liabilities", "total_liabilities", "total_equity", "parent_equity",
    "revenue", "operating_cost", "operating_profit", "total_profit", "net_profit", "parent_net_profit",
    "operating_cash_flow", "investing_cash_flow", "financing_cash_flow",
]
