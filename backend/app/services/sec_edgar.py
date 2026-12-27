"""美国证监会 SEC EDGAR 官方英文年报（10-K / 20-F）检索、XBRL 三大报表提取与全文分页服务。

完全免费、无需 API Key，仅需合规 User-Agent 标识即可直连 data.sec.gov / www.sec.gov：
1. 全量 10,000+ 家美股上市公司内存缓存 + 中英文俗称模糊检索（苹果/AAPL、英伟达/NVDA、特斯拉/TSLA 等）；
2. 官方 XBRL companyfacts 接口提取精准 US-GAAP / IFRS 三大报表数值（支持 USD / CNY / HKD / EUR 等原币种）；
3. 自动拉取 10-K / 20-F 原文 HTML 并清洗分页，供大模型生成中文智能研报、业务画像与跨语言 Hybrid RAG 问答。
"""
import difflib
import html
import logging
import re
import threading
import time
from datetime import datetime
from html.parser import HTMLParser
from typing import Dict, List, Optional, Tuple
import xml.etree.ElementTree as ET

import httpx

from ..parser.financial_extractor import match_label, normalize_signs, run_checks
from ..parser.items import CORE_KEYS, ITEMS
from ..parser.utils import parse_number

logger = logging.getLogger(__name__)

_SEC_HEADERS = {
    "User-Agent": "SmartFinReportAnalyzer/1.0 (SHU-Thesis-Project; contact@finreport.local)",
    "Accept-Encoding": "gzip, deflate",
}

# 高频美股/中概股中文俗称 -> Ticker 映射
_US_ALIASES: Dict[str, str] = {
    "苹果": "AAPL",
    "apple": "AAPL",
    "英伟达": "NVDA",
    "辉达": "NVDA",
    "老黄": "NVDA",
    "nvidia": "NVDA",
    "微软": "MSFT",
    "microsoft": "MSFT",
    "特斯拉": "TSLA",
    "tesla": "TSLA",
    "谷歌": "GOOGL",
    "字母表": "GOOGL",
    "google": "GOOGL",
    "alphabet": "GOOGL",
    "亚马逊": "AMZN",
    "amazon": "AMZN",
    "脸书": "META",
    "meta": "META",
    "facebook": "META",
    "台积电": "TSM",
    "tsmc": "TSM",
    "阿里巴巴": "BABA",
    "阿里": "BABA",
    "alibaba": "BABA",
    "拼多多": "PDD",
    "pinduoduo": "PDD",
    "京东": "JD",
    "百度": "BIDU",
    "网易": "NTES",
    "蔚来": "NIO",
    "小鹏": "XPEV",
    "理想": "LI",
    "奈飞": "NFLX",
    "网飞": "NFLX",
    "netflix": "NFLX",
    "英特尔": "INTC",
    "intel": "INTC",
    "超微": "AMD",
    "amd": "AMD",
    "博通": "AVGO",
    "broadcom": "AVGO",
    "高通": "QCOM",
    "qualcomm": "QCOM",
    "甲骨文": "ORCL",
    "oracle": "ORCL",
    "可口可乐": "KO",
    "沃尔玛": "WMT",
    "摩根大通": "JPM",
    "巴菲特": "BRK-B",
    "伯克希尔": "BRK-B",
    "星巴克": "SBUX",
    "耐克": "NKE",
    "迪士尼": "DIS",
    "礼来": "LLY",
    "诺和诺德": "NVO",
    "阿斯麦": "ASML",
    "波音": "BA",
    "麦当劳": "MCD",
    "开市客": "COST",
    "好市多": "COST",
    "costco": "COST",
    "思科": "CSCO",
    "ibm": "IBM",
    "paypal": "PYPL",
    "uber": "UBER",
    "优步": "UBER",
    "爱彼迎": "ABNB",
    "airbnb": "ABNB",
    "palantir": "PLTR",
    "coinbase": "COIN",
}

# 30 个标准科目 -> US-GAAP & IFRS XBRL 标签优先级列表
_XBRL_TAG_MAP: Dict[str, List[str]] = {
    # 资产负债表（instant）
    "cash": [
        "CashAndCashEquivalentsAtCarryingValue",
        "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
        "CashAndCashEquivalents",
    ],
    "accounts_receivable": [
        "AccountsReceivableNetCurrent",
        "ReceivablesNetCurrent",
        "CurrentTradeReceivables",
        "TradeAndOtherCurrentReceivables",
        "AccountsAndOtherReceivablesNetCurrent",
    ],
    "inventory": ["InventoryNet", "Inventories"],
    "current_assets": ["AssetsCurrent", "CurrentAssets"],
    "fixed_assets": ["PropertyPlantAndEquipmentNet", "PropertyPlantAndEquipment"],
    "total_assets": ["Assets"],
    "short_term_loans": [
        "ShortTermBorrowings",
        "CommercialPaper",
        "LongTermDebtCurrent",
        "CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings",
    ],
    "current_liabilities": ["LiabilitiesCurrent", "CurrentLiabilities"],
    "non_current_liabilities": ["LiabilitiesNoncurrent", "NoncurrentLiabilities"],
    "total_liabilities": ["Liabilities"],
    "parent_equity": [
        "StockholdersEquity",
        "EquityAttributableToOwnersOfParent",
        "PartnersCapital",
    ],
    "total_equity": [
        "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
        "StockholdersEquity",
        "Equity",
    ],
    "retained_earnings": [
        "RetainedEarningsAccumulatedDeficit",
        "RetainedEarnings",
    ],
    # 利润表（duration >= 300 days）
    "revenue": [
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
        "Revenues",
        "SalesRevenueNet",
        "Revenue",
    ],
    "total_revenue": [
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "Revenues",
        "SalesRevenueNet",
        "Revenue",
    ],
    "operating_cost": [
        "CostOfRevenue",
        "CostOfGoodsAndServicesSold",
        "CostOfGoodsAndServiceExcludingDepreciationDepletionAndAmortization",
        "CostOfSales",
    ],
    "selling_expense": ["SellingAndMarketingExpense", "SellingExpense", "DistributionCosts"],
    "admin_expense": [
        "GeneralAndAdministrativeExpense",
        "SellingGeneralAndAdministrativeExpense",
        "AdministrativeExpense",
    ],
    "rd_expense": [
        "ResearchAndDevelopmentExpense",
        "ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost",
    ],
    "finance_expense": ["InterestExpense", "FinanceCosts", "InterestAndDebtExpense"],
    "interest_expense": ["InterestExpense", "InterestExpenseDebt", "FinanceCosts"],
    "operating_profit": ["OperatingIncomeLoss", "ProfitLossFromOperatingActivities"],
    "total_profit": [
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
        "ProfitLossBeforeTax",
        "AccountingProfit",
    ],
    "income_tax": ["IncomeTaxExpenseBenefit", "IncomeTaxExpenseContinuingOperations"],
    "net_profit": ["ProfitLoss", "NetIncomeLoss"],
    "parent_net_profit": ["NetIncomeLoss", "ProfitLossAttributableToOwnersOfParent"],
    # 现金流量表（duration >= 300 days）
    "operating_cash_flow": [
        "NetCashProvidedByUsedInOperatingActivities",
        "CashFlowsFromUsedInOperatingActivities",
    ],
    "investing_cash_flow": [
        "NetCashProvidedByUsedInInvestingActivities",
        "CashFlowsFromUsedInInvestingActivities",
    ],
    "financing_cash_flow": [
        "NetCashProvidedByUsedInFinancingActivities",
        "CashFlowsFromUsedInFinancingActivities",
    ],
    "capex": [
        "PaymentsToAcquirePropertyPlantAndEquipment",
        "PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
        "PaymentsToAcquireProductiveAssets",
    ],
    "cash_increase": [
        "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalentsPeriodIncreaseDecreaseIncludingExchangeRateEffect",
        "CashAndCashEquivalentsPeriodIncreaseDecrease",
        "IncreaseDecreaseInCashAndCashEquivalents",
    ],
}

_INSTANT_KEYS = {i.key for i in ITEMS if i.statement == "balance"}

# 全量美股列表缓存（24h）与 XBRL companyfacts 缓存（30min）
_TICKER_LOCK = threading.Lock()
_TICKER_CACHE: List[dict] = []
_TICKER_TS: float = 0.0
_TICKER_TTL = 24 * 3600

_FACTS_LOCK = threading.Lock()
_FACTS_CACHE: Dict[str, Tuple[float, dict]] = {}
_FACTS_TTL = 1800


_CIK_RE = re.compile(r"^\d{1,10}$")
_R_HTM_RE = re.compile(r"^R\d+\.htm$", re.I)


def validate_cik(cik: str) -> str:
    raw = str(cik or "").strip()
    if not _CIK_RE.match(raw):
        raise ValueError("非法的 SEC CIK 编号")
    return raw.zfill(10)


def is_valid_sec_url(url: str) -> bool:
    """严格校验 SEC EDGAR 原文链接，防止 SSRF 与 javascript: URI 注入。"""
    if not url or not isinstance(url, str):
        return False
    from urllib.parse import urlparse

    if "\\" in url or "@" in url or ".." in url:
        return False
    p = urlparse(url.strip())
    return (
        p.scheme == "https"
        and p.hostname == "www.sec.gov"
        and p.path.startswith("/Archives/edgar/")
        and not p.params
    )


def _client(timeout: float = 20.0) -> httpx.Client:
    return httpx.Client(timeout=timeout, trust_env=False, headers=_SEC_HEADERS, follow_redirects=False)


def _load_all_us_tickers() -> List[dict]:
    global _TICKER_CACHE, _TICKER_TS
    now = time.time()
    with _TICKER_LOCK:
        if _TICKER_CACHE and (now - _TICKER_TS) < _TICKER_TTL:
            return _TICKER_CACHE

    with _client(15.0) as client:
        resp = client.get("https://www.sec.gov/files/company_tickers.json")
        resp.raise_for_status()
        raw = resp.json() or {}

    parsed = []
    seen = set()
    for item in raw.values():
        ticker = str(item.get("ticker") or "").strip().upper()
        cik = str(item.get("cik_str") or "").strip().zfill(10)
        title = str(item.get("title") or ticker).strip()
        if not ticker or ticker in seen:
            continue
        seen.add(ticker)
        parsed.append({
            "ticker": ticker,
            "ticker_low": ticker.lower(),
            "cik": cik,
            "name": title,
            "name_low": title.lower(),
        })
    if parsed:
        with _TICKER_LOCK:
            _TICKER_CACHE = parsed
            _TICKER_TS = now
    return parsed


def fuzzy_search_us_list(stocks: List[dict], keyword: str, limit: int = 10) -> List[dict]:
    raw = (keyword or "").strip()
    if not raw or not stocks:
        return []
    q_low = raw.lower()
    compact = re.sub(r"[\s\-_\.,]+", "", q_low)
    by_ticker = {s["ticker"]: s for s in stocks}
    scored: Dict[str, Tuple[float, str, dict]] = {}

    def _offer(s: dict, score: float, hint: str):
        prev = scored.get(s["ticker"])
        if prev is None or score > prev[0]:
            scored[s["ticker"]] = (score, hint, s)

    # 1. 中文/常用英文别名命中
    for k in (q_low, compact):
        tk = _US_ALIASES.get(k)
        if tk and tk in by_ticker:
            _offer(by_ticker[tk], 100.0, "中文/俗称匹配")
    for alias_k, tk in _US_ALIASES.items():
        if len(q_low) >= 2 and (q_low in alias_k or alias_k in q_low) and tk in by_ticker:
            _offer(by_ticker[tk], 94.0, "别名模糊")

    # 2. Ticker & 英文公司名打分
    if compact.isascii():
        for s in stocks:
            tl = s["ticker_low"]
            nl = s["name_low"]
            if q_low == tl or compact == tl:
                _offer(s, 100.0, "代码精确")
                continue
            if tl.startswith(q_low):
                _offer(s, 93.0 - len(tl) * 0.5, "代码前缀")
                continue
            if nl.startswith(q_low):
                _offer(s, 91.0, "名称前缀")
                continue
            if q_low in nl:
                _offer(s, 85.0 - len(nl) * 0.05, "名称包含")
                continue
            if len(q_low) >= 3:
                ratio = difflib.SequenceMatcher(None, q_low, nl[: max(len(q_low) + 8, 16)]).ratio()
                if ratio >= 0.68:
                    _offer(s, 55.0 + ratio * 22.0, "容错纠偏")

    ranked = sorted(scored.values(), key=lambda x: (-x[0], x[2]["ticker"]))[:limit]
    return [
        {
            "ticker": s["ticker"],
            "cik": s["cik"],
            "name": s["name"],
            "match_hint": hint,
        }
        for _, hint, s in ranked
    ]


def search_us_stocks(keyword: str, limit: int = 10) -> List[dict]:
    stocks = _load_all_us_tickers()
    return fuzzy_search_us_list(stocks, keyword, limit=min(max(limit, 1), 20))


def list_us_annual_reports(cik: str, ticker: str, company_name: str = "", limit: int = 5) -> List[dict]:
    """查询指定美股公司的历年 10-K / 20-F 正式年度报告列表。"""
    cik10 = validate_cik(cik)
    cik_int = str(int(cik10))
    with _client(15.0) as client:
        resp = client.get(f"https://data.sec.gov/submissions/CIK{cik10}.json")
        resp.raise_for_status()
        sub = resp.json() or {}

    entity_name = company_name or sub.get("name") or ticker
    recent = (sub.get("filings") or {}).get("recent") or {}
    forms = recent.get("form") or []
    filing_dates = recent.get("filingDate") or []
    report_dates = recent.get("reportDate") or []
    accessions = recent.get("accessionNumber") or []
    primary_docs = recent.get("primaryDocument") or []

    results = []
    seen_years = set()
    for i, form in enumerate(forms):
        if form not in ("10-K", "20-F"):
            continue
        rdate = (report_dates[i] if i < len(report_dates) else "") or (filing_dates[i] if i < len(filing_dates) else "")
        fdate = filing_dates[i] if i < len(filing_dates) else ""
        if not rdate or len(rdate) < 4:
            continue
        try:
            year = int(rdate[:4])
        except ValueError:
            continue
        if year in seen_years:
            continue
        seen_years.add(year)
        acc = accessions[i] if i < len(accessions) else ""
        doc = primary_docs[i] if i < len(primary_docs) else ""
        acc_nodash = acc.replace("-", "")
        sec_url = f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_nodash}/{doc}" if (acc_nodash and doc) else ""
        results.append({
            "accession": acc,
            "cik": cik10,
            "ticker": ticker.upper(),
            "company_name": entity_name,
            "form": form,
            "year": year,
            "report_date": rdate,
            "filing_date": fdate,
            "title": f"{entity_name} ({ticker.upper()}) FY{year} Form {form} Annual Report",
            "sec_url": sec_url,
        })
        if len(results) >= limit:
            break
    results.sort(key=lambda x: x["year"], reverse=True)
    return results


def _get_company_facts(cik10: str) -> dict:
    now = time.time()
    with _FACTS_LOCK:
        cached = _FACTS_CACHE.get(cik10)
        if cached and (now - cached[0]) < _FACTS_TTL:
            return cached[1]
    with _client(20.0) as client:
        resp = client.get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik10}.json")
        resp.raise_for_status()
        data = resp.json() or {}
    with _FACTS_LOCK:
        # 限制单进程缓存上限，防止多 prefork Celery worker 缓存过大导致 OOM
        if len(_FACTS_CACHE) >= 5:
            oldest = min(_FACTS_CACHE.items(), key=lambda kv: kv[1][0])[0]
            _FACTS_CACHE.pop(oldest, None)
        _FACTS_CACHE[cik10] = (now, data)
    return data


def _parse_date(s: Optional[str]) -> Optional[datetime]:
    if not s or len(s) < 10:
        return None
    try:
        return datetime.strptime(s[:10], "%Y-%m-%d")
    except ValueError:
        return None


def _pick_xbrl_value(
    facts_root: dict,
    tags: List[str],
    target_end: datetime,
    is_instant: bool,
    preferred_currency: Optional[str] = None,
) -> Tuple[Optional[float], Optional[str]]:
    """从 us-gaap / ifrs-full 事实库中精准挑选匹配目标财年截止日的年度数值。"""
    namespaces = [facts_root.get("us-gaap") or {}, facts_root.get("ifrs-full") or {}]
    for ns in namespaces:
        for tag in tags:
            node = ns.get(tag)
            if not node:
                continue
            units_dict = node.get("units") or {}
            if not units_dict:
                continue
            # 优先选用主货币（USD 等），排除 shares/pure
            cur_keys = [k for k in units_dict if k.isalpha() and len(k) == 3]
            if not cur_keys:
                continue
            chosen_cur = preferred_currency if (preferred_currency in cur_keys) else ("USD" if "USD" in cur_keys else cur_keys[0])
            entries = units_dict.get(chosen_cur) or []

            best = None
            for e in entries:
                if e.get("form") not in ("10-K", "20-F", "10-K/A", "20-F/A"):
                    continue
                val = e.get("val")
                if val is None:
                    continue
                end_dt = _parse_date(e.get("end"))
                if end_dt is None:
                    continue
                day_diff = abs((end_dt - target_end).days)
                if day_diff > 45:
                    continue
                if not is_instant:
                    start_dt = _parse_date(e.get("start"))
                    if start_dt is None or (end_dt - start_dt).days < 300:
                        continue
                filed_str = e.get("filed") or ""
                # 距离目标财年截止日最近且申报日期最新者优先
                rank = (-day_diff, filed_str)
                if best is None or rank > best[0]:
                    best = (rank, float(val), chosen_cur)
            if best is not None:
                return best[1], best[2]
    return None, preferred_currency


def _detect_primary_currency(facts_root: dict) -> str:
    """按年报（10-K/20-F）历史记录条数最多的原则识别主报告币种（避免误选中概股/台积电的 USD 便利折算列）。"""
    counts: Dict[str, int] = {}
    probe_tags = ("Assets", "RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "Revenue")
    for ns_name in ("us-gaap", "ifrs-full"):
        ns = facts_root.get(ns_name) or {}
        for tag in probe_tags:
            node = ns.get(tag)
            if not node:
                continue
            for u, entries in (node.get("units") or {}).items():
                if not (u.isalpha() and len(u) == 3):
                    continue
                annual_cnt = sum(1 for e in entries if e.get("form") in ("10-K", "20-F", "10-K/A", "20-F/A"))
                if annual_cnt > 0:
                    counts[u] = counts.get(u, 0) + annual_cnt
    if not counts:
        return "USD"
    return max(counts.items(), key=lambda kv: (kv[1], kv[0] == "USD"))[0]


class _SecTableParser(HTMLParser):
    """解析 SEC FilingSummary R*.htm 报表表格为二维文本行。"""

    def __init__(self):
        super().__init__()
        self.rows: List[List[str]] = []
        self._cur: List[str] = []
        self._cell: List[str] = []
        self._in_cell = False

    def handle_starttag(self, tag, attrs):
        t = tag.lower()
        if t == "tr":
            self._cur = []
        elif t in ("td", "th"):
            self._cell = []
            self._in_cell = True

    def handle_endtag(self, tag):
        t = tag.lower()
        if t in ("td", "th") and self._in_cell:
            self._in_cell = False
            txt = re.sub(r"\s+", " ", html.unescape("".join(self._cell))).strip()
            self._cur.append(txt)
        elif t == "tr" and any(c for c in self._cur):
            self.rows.append(self._cur)

    def handle_data(self, data):
        if self._in_cell:
            self._cell.append(data)


def _extract_from_filing_summary(sec_url: str, fiscal_year: int) -> Optional[dict]:
    """Tier-2 兜底：当 SEC companyfacts 尚未索引最新 20-F/IFRS 年报时，直接解析 FilingSummary.xml 指向的三张 R*.htm 标准表。"""
    if not is_valid_sec_url(sec_url) or "/" not in sec_url:
        return None
    base_dir = sec_url.rsplit("/", 1)[0] + "/"
    try:
        with _client(15.0) as client:
            sm = client.get(base_dir + "FilingSummary.xml")
            if sm.status_code != 200:
                return None
            root = ET.fromstring(sm.text)
            stmt_files: Dict[str, str] = {}
            for rep in root.findall(".//Report"):
                sname = (rep.findtext("ShortName") or "").lower()
                hfile = (rep.findtext("HtmlFileName") or "").strip()
                if not hfile or not _R_HTM_RE.match(hfile):
                    continue
                if "parenthetical" in sname or "details" in sname or "policies" in sname:
                    continue
                if "balance" not in stmt_files and any(k in sname for k in ("balance sheet", "financial position")):
                    stmt_files["balance"] = hfile
                elif "income" not in stmt_files and any(
                    k in sname for k in ("statements of operations", "statements of income", "profit or loss", "income statements")
                ):
                    stmt_files["income"] = hfile
                elif "cashflow" not in stmt_files and "cash flow" in sname:
                    stmt_files["cashflow"] = hfile

            if not stmt_files:
                return None

            values: Dict[str, dict] = {
                item.key: {
                    "name": item.name,
                    "statement": item.statement,
                    "current": None,
                    "previous": None,
                    "source": None,
                    "page": None,
                }
                for item in ITEMS
            }
            detected_currency = "USD"

            for st_key, hfile in stmt_files.items():
                r_html = client.get(base_dir + hfile)
                if r_html.status_code != 200:
                    continue
                tp = _SecTableParser()
                tp.feed(r_html.text)
                if len(tp.rows) < 4:
                    continue

                header_blob = " ".join(" ".join(r) for r in tp.rows[:3])
                # 1. 单位识别
                mult = 1.0
                if re.search(r"in\s+billions", header_blob, re.I):
                    mult = 1e9
                elif re.search(r"in\s+millions", header_blob, re.I):
                    mult = 1e6
                elif re.search(r"in\s+thousands", header_blob, re.I):
                    mult = 1e3

                # 2. 列头定位：优先选择同一主币种（非便利 USD 重复列）的当年与上年列
                col_headers = tp.rows[1] if len(tp.rows) > 1 else []
                sample_row_len = max((len(r) for r in tp.rows[2:8]), default=0)
                # 若表头行含第 0 列空标签占位，裁掉第 0 列使索引与 data_cells=row[1:] 精确对齐
                if sample_row_len >= 2 and len(col_headers) == sample_row_len and not re.search(r"20\d{2}", col_headers[0] or ""):
                    col_headers = col_headers[1:]
                col_meta = []
                for ci, htxt in enumerate(col_headers):
                    m_y = re.search(r"(20\d{2})", htxt)
                    m_c = re.search(r"\b(TWD|CNY|RMB|HKD|EUR|JPY|GBP|USD)\b", htxt)
                    col_meta.append((ci, int(m_y.group(1)) if m_y else None, m_c.group(1) if m_c else None))

                # 找出出现最多的非空币种作为主币种（如 TSMC 表头有 3 列 TWD、1 列 USD -> 选 TWD）
                cur_votes: Dict[str, int] = {}
                for _, _, cc in col_meta:
                    if cc:
                        norm_c = "CNY" if cc == "RMB" else cc
                        cur_votes[norm_c] = cur_votes.get(norm_c, 0) + 1
                if cur_votes:
                    detected_currency = max(cur_votes.items(), key=lambda kv: kv[1])[0]

                # 确定本期列和上期列在数据行中的索引（数据行第 0 列是标签，col_headers 通常不含标签列，需要按行宽对齐）
                chosen_cur_col, chosen_prev_col = 0, 1
                matching_cols = [
                    (ci, yr) for ci, yr, cc in col_meta
                    if yr is not None and (not cur_votes or (cc and ("CNY" if cc == "RMB" else cc) == detected_currency))
                ]
                if matching_cols:
                    matching_cols.sort(key=lambda x: x[1], reverse=True)
                    chosen_cur_col = matching_cols[0][0]
                    if len(matching_cols) >= 2:
                        chosen_prev_col = matching_cols[1][0]

                # 3. 逐行匹配科目并取对应列数值
                for row in tp.rows[2:]:
                    if len(row) < 2:
                        continue
                    label_txt = row[0]
                    if not label_txt:
                        continue
                    key = match_label(label_txt.split(), st_key)
                    if not key or values[key]["current"] is not None:
                        continue
                    data_cells = row[1:]
                    c_val = parse_number(data_cells[chosen_cur_col]) if chosen_cur_col < len(data_cells) else None
                    p_val = parse_number(data_cells[chosen_prev_col]) if chosen_prev_col < len(data_cells) else None
                    if c_val is not None:
                        values[key]["current"] = round(c_val * mult, 2)
                        values[key]["previous"] = round(p_val * mult, 2) if p_val is not None else None
                        values[key]["source"] = "sec_html_table"

            # 常见推导补全
            for period in ("current", "previous"):
                ta = values["total_assets"][period]
                tl = values["total_liabilities"][period]
                te = values["total_equity"][period]
                if ta is None and tl is not None and te is not None:
                    values["total_assets"][period] = round(tl + te, 2)
                    values["total_assets"]["source"] = values["total_assets"]["source"] or "derived"
                    ta = values["total_assets"][period]
                if tl is None and ta is not None and te is not None:
                    values["total_liabilities"][period] = round(ta - te, 2)
                    values["total_liabilities"]["source"] = values["total_liabilities"]["source"] or "derived"
                if values["parent_equity"][period] is None and te is not None:
                    values["parent_equity"][period] = te
                    values["parent_equity"]["source"] = values["parent_equity"]["source"] or "derived"
                if values["parent_net_profit"][period] is None and values["net_profit"][period] is not None:
                    values["parent_net_profit"][period] = values["net_profit"][period]
                    values["parent_net_profit"]["source"] = values["parent_net_profit"]["source"] or "derived"
                if values["total_revenue"][period] is None and values["revenue"][period] is not None:
                    values["total_revenue"][period] = values["revenue"][period]
                    values["total_revenue"]["source"] = values["total_revenue"]["source"] or "derived"

            normalize_signs(values)
            return {
                "entity_name": "",
                "currency": detected_currency,
                "unit": detected_currency,
                "sections": {},
                "checks": run_checks(values),
                "items": values,
                "source_type": "sec_html_table",
            }
    except Exception as e:
        logger.warning("SEC FilingSummary.xml 兜底解析失败：%s", e)
        return None


def extract_xbrl_financials(cik: str, report_date: str, fiscal_year: int, sec_url: str = "") -> dict:
    """提取指定美股财年的完整三大报表（Tier-1 官方 XBRL + Tier-2 FilingSummary 表格自动兜底）。"""
    cik10 = validate_cik(cik)
    raw = _get_company_facts(cik10)
    facts_root = raw.get("facts") or {}

    safe_fy = max(1990, min(2100, int(fiscal_year or 2025)))
    cur_dt = _parse_date(report_date) or datetime(safe_fy, 12, 31)
    prev_dt = datetime(cur_dt.year - 1, cur_dt.month, min(cur_dt.day, 28))

    currency = _detect_primary_currency(facts_root)

    values: Dict[str, dict] = {}
    for item in ITEMS:
        tags = _XBRL_TAG_MAP.get(item.key) or []
        is_inst = item.key in _INSTANT_KEYS
        cur_v, _ = _pick_xbrl_value(facts_root, tags, cur_dt, is_instant=is_inst, preferred_currency=currency)
        prev_v, _ = _pick_xbrl_value(facts_root, tags, prev_dt, is_instant=is_inst, preferred_currency=currency)
        values[item.key] = {
            "name": item.name,
            "statement": item.statement,
            "current": cur_v,
            "previous": prev_v,
            "source": "sec_xbrl" if (cur_v is not None or prev_v is not None) else None,
            "page": None,
        }

    # 常见美股推导补全（如总负债 = 总资产 - 所有者权益；归母净利 = 净利润）
    for period in ("current", "previous"):
        ta = values["total_assets"][period]
        tl = values["total_liabilities"][period]
        te = values["total_equity"][period]
        if tl is None and ta is not None and te is not None:
            values["total_liabilities"][period] = round(ta - te, 2)
            values["total_liabilities"]["source"] = values["total_liabilities"]["source"] or "derived"
        if te is None and ta is not None and tl is not None:
            values["total_equity"][period] = round(ta - tl, 2)
            values["total_equity"]["source"] = values["total_equity"]["source"] or "derived"
        if values["parent_equity"][period] is None and values["total_equity"][period] is not None:
            values["parent_equity"][period] = values["total_equity"][period]
            values["parent_equity"]["source"] = values["parent_equity"]["source"] or "derived"
        if values["parent_net_profit"][period] is None and values["net_profit"][period] is not None:
            values["parent_net_profit"][period] = values["net_profit"][period]
            values["parent_net_profit"]["source"] = values["parent_net_profit"]["source"] or "derived"
        if values["total_revenue"][period] is None and values["revenue"][period] is not None:
            values["total_revenue"][period] = values["revenue"][period]
            values["total_revenue"]["source"] = values["total_revenue"]["source"] or "derived"

    normalize_signs(values)
    checks = run_checks(values)
    core_found = sum(1 for k in CORE_KEYS if values[k]["current"] is not None)
    if core_found < 8 and sec_url:
        fb = _extract_from_filing_summary(sec_url, fiscal_year)
        if fb:
            fb_found = sum(1 for k in CORE_KEYS if fb["items"][k]["current"] is not None)
            if fb_found > core_found:
                fb["entity_name"] = raw.get("entityName") or ""
                return fb

    return {
        "entity_name": raw.get("entityName") or "",
        "currency": currency,
        "unit": currency,
        "sections": {},
        "checks": checks,
        "items": values,
        "source_type": "sec_xbrl",
    }


class _HtmlTextExtractor(HTMLParser):
    """纯标准库轻量 HTML 清洗器，剔除 script/style/ix:hidden 并保留段落换行。"""

    def __init__(self):
        super().__init__()
        self._skip = 0
        self._parts: List[str] = []

    def handle_starttag(self, tag, attrs):
        t = tag.lower()
        if t in ("script", "style", "noscript", "ix:header", "ix:hidden"):
            self._skip += 1
        elif t in ("p", "div", "tr", "li", "h1", "h2", "h3", "h4", "br", "section"):
            self._parts.append("\n")

    def handle_endtag(self, tag):
        t = tag.lower()
        if t in ("script", "style", "noscript", "ix:header", "ix:hidden") and self._skip > 0:
            self._skip -= 1
        elif t in ("td", "th"):
            self._parts.append("  ")

    def handle_data(self, data):
        if self._skip == 0 and data:
            self._parts.append(data)

    def get_text(self) -> str:
        raw = html.unescape("".join(self._parts))
        lines = [re.sub(r"[ \t\xa0]+", " ", ln).strip() for ln in raw.splitlines()]
        cleaned = [ln for ln in lines if len(ln) >= 2]
        return "\n".join(cleaned)


def fetch_sec_filing_pages(sec_url: str, max_bytes: int = 8 * 1024 * 1024, max_pages: int = 110) -> List[str]:
    """下载 SEC 10-K / 20-F 原文 HTML，清洗为可读英文段落并按每页约 2200 字符切分为虚拟页。"""
    if not is_valid_sec_url(sec_url):
        return []
    try:
        chunks = []
        total = 0
        with _client(25.0) as client:
            with client.stream("GET", sec_url) as resp:
                resp.raise_for_status()
                for b in resp.iter_bytes(chunk_size=65536):
                    chunks.append(b)
                    total += len(b)
                    if total >= max_bytes:
                        break
        raw_html = b"".join(chunks).decode("utf-8", errors="ignore")
        parser = _HtmlTextExtractor()
        parser.feed(raw_html)
        full_text = parser.get_text()
        if not full_text:
            return []

        page_size = 2200
        pages: List[str] = []
        for i in range(0, len(full_text), page_size):
            piece = full_text[i:i + page_size].strip()
            if len(piece) >= 50:
                pages.append(piece)
            if len(pages) >= max_pages:
                break
        return pages
    except Exception as e:
        logger.warning("拉取 SEC 10-K 原文 HTML 失败（不影响 XBRL 财务数据）：%s", e)
        return []
