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

import httpx

from ..parser.financial_extractor import run_checks
from ..parser.items import ITEMS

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
        "CostOfGoodsAndServicesSold",
        "CostOfRevenue",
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


def _client(timeout: float = 20.0) -> httpx.Client:
    return httpx.Client(timeout=timeout, trust_env=False, headers=_SEC_HEADERS, follow_redirects=True)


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
    cik10 = str(cik).strip().zfill(10)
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
        year = int(rdate[:4])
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
        if len(_FACTS_CACHE) > 20:
            _FACTS_CACHE.clear()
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


def extract_xbrl_financials(cik: str, report_date: str, fiscal_year: int) -> dict:
    """提取指定美股财年的完整三大报表（含本期/上期数值、币种、会计恒等式校验）。"""
    cik10 = str(cik).strip().zfill(10)
    raw = _get_company_facts(cik10)
    facts_root = raw.get("facts") or {}

    cur_dt = _parse_date(report_date) or datetime(fiscal_year, 12, 31)
    prev_dt = datetime(cur_dt.year - 1, cur_dt.month, min(cur_dt.day, 28))

    # 先通过 Assets / Revenues 确定主报告币种
    _, currency = _pick_xbrl_value(facts_root, _XBRL_TAG_MAP["total_assets"], cur_dt, is_instant=True)
    if not currency:
        _, currency = _pick_xbrl_value(facts_root, _XBRL_TAG_MAP["revenue"], cur_dt, is_instant=False)
    currency = currency or "USD"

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

    checks = run_checks(values)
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


def fetch_sec_filing_pages(sec_url: str, max_bytes: int = 8 * 1024 * 1024, max_pages: int = 90) -> List[str]:
    """下载 SEC 10-K / 20-F 原文 HTML，清洗为可读英文段落并按每页约 2200 字符切分为虚拟页。"""
    if not sec_url or not sec_url.startswith("https://www.sec.gov/Archives/edgar/"):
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
