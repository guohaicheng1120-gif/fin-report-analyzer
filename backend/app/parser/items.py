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
    FinancialItem("cash", "货币资金", "balance", ["货币资金", "现金及存放中央银行款项", "现金", "cashandcashequivalents", "cashandcashequivalentsatendofyear", "cashandduefrombanks"]),
    FinancialItem("accounts_receivable", "应收账款", "balance", ["应收账款", "accountsreceivable", "accountsreceivablenet", "tradereceivables", "notesandaccountsreceivablenet", "receivablesfromrelatedparties"]),
    FinancialItem("inventory", "存货", "balance", ["存货", "inventories", "inventory", "inventoriesnet"]),
    FinancialItem("current_assets", "流动资产合计", "balance", ["流动资产合计", "totalcurrentassets"]),
    FinancialItem("fixed_assets", "固定资产", "balance", ["固定资产", "propertyplantandequipmentnet", "propertyandequipmentnet", "propertyplantandequipment"]),
    FinancialItem("total_assets", "资产总计", "balance", ["资产总计", "资产合计", "资产总额", "totalassets"]),
    FinancialItem("short_term_loans", "短期借款", "balance", ["短期借款", "shorttermdebt", "shorttermborrowings", "shorttermloans", "commercialpaper"]),
    FinancialItem("current_liabilities", "流动负债合计", "balance", ["流动负债合计", "totalcurrentliabilities"]),
    FinancialItem("non_current_liabilities", "非流动负债合计", "balance", ["非流动负债合计", "totalnoncurrentliabilities", "totalnon-currentliabilities"]),
    FinancialItem("total_liabilities", "负债合计", "balance", ["负债合计", "负债总计", "totalliabilities"]),
    FinancialItem(
        "parent_equity",
        "归属于母公司所有者权益合计",
        "balance",
        [
            "归属于母公司所有者权益合计", "归属于母公司股东权益合计", "归属于母公司所有者权益", "归属于母公司股东权益",
            "归属于本行股东权益合计", "归属于本行股东的权益合计", "归属于本行股东权益",
            "equityattributabletoownersofthecompany",
            "equityattributabletoshareholdersoftheparent", "totalequityattributabletoshareholdersoftheparent",
        ],
    ),
    FinancialItem("total_equity", "所有者权益合计", "balance", ["所有者权益合计", "股东权益合计", "股东权益总计", "所有者权益总计", "权益合计", "totalequity", "totalstockholdersequity", "totalshareholdersequity"]),
    FinancialItem("retained_earnings", "未分配利润", "balance", ["未分配利润", "留存收益", "retainedearnings", "retainedearningsaccumulateddeficit", "accumulateddeficit"]),
    # ---------------- 利润表 ----------------
    FinancialItem("total_revenue", "营业总收入", "income", ["营业总收入", "营业收入合计", "totalrevenues", "totalnetsales", "totalrevenue", "netrevenue", "totalnetrevenue"]),
    FinancialItem("revenue", "营业收入", "income", ["营业收入", "营业收入合计", "revenue", "revenues", "netsales", "netrevenue", "totalnetsales", "totalrevenues", "totalrevenue"]),
    FinancialItem("operating_cost", "营业成本", "income", ["营业成本", "costofsales", "costofrevenue", "costofrevenues", "totalcostofsales", "costofgoodssold", "costofgoodsandservicessold"]),
    FinancialItem("selling_expense", "销售费用", "income", ["销售费用", "salesandmarketing", "sellingandmarketing", "marketing"]),
    FinancialItem("admin_expense", "管理费用", "income", ["管理费用", "sellinggeneralandadministrative", "generalandadministrative"]),
    FinancialItem("rd_expense", "研发费用", "income", ["研发费用", "researchanddevelopment", "researchanddevelopmentexpenses"]),
    FinancialItem("finance_expense", "财务费用", "income", ["财务费用", "financecosts"]),
    FinancialItem("interest_expense", "利息费用", "income", ["利息费用", "interestexpense"]),
    FinancialItem("operating_profit", "营业利润", "income", ["营业利润", "operatingincome", "incomefromoperations", "operatingprofit", "profitfromoperations"]),
    FinancialItem("total_profit", "利润总额", "income", ["利润总额", "incomebeforeprovisionforincometaxes", "incomebeforeincometaxes", "incomebeforeincometax", "profitbeforetax", "profitbeforeincometax"]),
    FinancialItem("income_tax", "所得税费用", "income", ["所得税费用", "所得税", "所得税/贷项", "provisionforincometaxes", "incometaxexpense", "incometaxes"]),
    FinancialItem("net_profit", "净利润", "income", ["净利润", "netincome", "profitfortheyear", "netprofit"]),
    FinancialItem(
        "parent_net_profit",
        "归属于母公司所有者的净利润",
        "income",
        [
            "归属于母公司所有者的净利润", "归属于母公司股东的净利润", "归属于母公司的净利润",
            "归属于本行股东的净利润", "本行股东的净利润",
            "netincomeattributabletocommonstockholders", "profitattributabletoownersofthecompany",
            "netincomeattributabletoshareholdersoftheparent", "shareholdersoftheparent",
        ],
    ),
    # ---------------- 现金流量表 ----------------
    FinancialItem(
        "operating_cash_flow",
        "经营活动产生的现金流量净额",
        "cashflow",
        [
            "经营活动产生的现金流量净额", "经营活动使用的现金流量净额", "经营活动产生/的现金流量净额", "经营活动/产生的现金流量净额",
            "cashgeneratedbyoperatingactivities", "netcashprovidedbyoperatingactivities",
            "netcashgeneratedbyoperatingactivities", "netcashflowsfromoperatingactivities",
            "netcashgeneratedfromoperatingactivities",
        ],
    ),
    FinancialItem(
        "investing_cash_flow",
        "投资活动产生的现金流量净额",
        "cashflow",
        [
            "投资活动产生的现金流量净额", "投资活动使用的现金流量净额", "投资活动产生/的现金流量净额", "投资活动/产生的现金流量净额",
            "cashusedininvestingactivities", "netcashusedininvestingactivities",
            "netcashprovidedbyinvestingactivities", "netcashusedbyinvestingactivities",
        ],
    ),
    FinancialItem(
        "financing_cash_flow",
        "筹资活动产生的现金流量净额",
        "cashflow",
        [
            "筹资活动产生的现金流量净额", "筹资活动使用的现金流量净额", "筹资活动产生/的现金流量净额", "筹资活动/产生的现金流量净额",
            "cashusedinfinancingactivities", "netcashusedinfinancingactivities",
            "netcashprovidedbyfinancingactivities", "netcashusedbyfinancingactivities",
        ],
    ),
    FinancialItem(
        "capex",
        "购建固定资产、无形资产和其他长期资产支付的现金",
        "cashflow",
        [
            "购建固定资产、无形资产和其他长期资产支付的现金", "购建固定资产、无形资产和其他长期资产所支付的现金",
            "购建固定资产和其他资产所支付的现金", "购建固定资产和其他资产支付的现金",
            "paymentsforacquisitionofpropertyplantandequipment", "purchasesofpropertyandequipment",
            "acquisitionsofpropertyplantandequipment", "capitalexpenditures",
        ],
    ),
    FinancialItem(
        "cash_increase",
        "现金及现金等价物净增加额",
        "cashflow",
        [
            "现金及现金等价物净增加额", "现金及现金等价物净增加/额", "现金及现金等价物净/增加额",
            "netincreaseincashandcashequivalents", "increaseincashcashequivalentsandrestrictedcash",
            "netincreaseinorcashandcashequivalents",
        ],
    ),
]

ITEM_BY_KEY: Dict[str, FinancialItem] = {i.key: i for i in ITEMS}

# 每张报表：别名 -> key（英文别名统一小写匹配）
ALIAS_MAP: Dict[str, Dict[str, str]] = {}
for _item in ITEMS:
    for _alias in _item.aliases:
        ALIAS_MAP.setdefault(_item.statement, {})[_alias.lower()] = _item.key

# 用于验收准确率的核心科目（技术指标：关键科目提取准确率 ≥ 90%）
CORE_KEYS = [
    "cash", "accounts_receivable", "inventory", "current_assets", "total_assets",
    "current_liabilities", "total_liabilities", "total_equity", "parent_equity",
    "revenue", "operating_cost", "operating_profit", "total_profit", "net_profit", "parent_net_profit",
    "operating_cash_flow", "investing_cash_flow", "financing_cash_flow",
]
