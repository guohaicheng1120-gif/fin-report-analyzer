"""三大报表关键科目提取。

思路：
1. 在全文中定位“合并资产负债表 / 合并利润表 / 合并现金流量表”所在页（到“母公司××表”为止）；
2. 用 pdfplumber 按行提取文本，逐行解析“科目名称 + 本期金额 + 上期金额”；
3. 再用表格提取结果补全缺失科目；
4. 统一换算为“元”，并做会计恒等式等合理性校验。
"""
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

import pdfplumber

from .items import ALIAS_MAP, ITEM_BY_KEY, ITEMS
from .utils import UNIT_MULTIPLIER, is_amount_token, is_empty_token, normalize_name, parse_number

SECTION_RULES = {
    "balance": {
        "start": [
            "合并资产负债表", "合并及公司资产负债表", "合并及母公司资产负债表",
            "consolidatedbalancesheets", "consolidatedbalancesheet", "consolidatedstatementsoffinancialposition",
        ],
        "end": [
            "母公司资产负债表", "公司资产负债表", "资产负债表（母公司）", "合并利润表", "合并及公司利润表", "合并及母公司利润表",
            "consolidatedstatementsofoperations", "consolidatedstatementsofincome", "consolidatedstatementsofcashflows",
            "consolidatedstatementsofshareholdersequity", "consolidatedstatementsofstockholdersequity",
        ],
        "anchors": ["货币资金", "流动资产", "现金及存放中央银行款项", "资产总计", "资产合计", "totalassets", "currentassets"],
    },
    "income": {
        "start": [
            "合并利润表", "合并损益表", "合并及公司利润表", "合并及母公司利润表",
            "consolidatedstatementsofoperations", "consolidatedstatementsofincome", "consolidatedincomestatements",
        ],
        "end": [
            "母公司利润表", "公司利润表", "利润表（母公司）", "母公司损益表", "公司损益表", "合并现金流量表", "合并及公司现金流量表", "合并及母公司现金流量表",
            "consolidatedstatementsofcomprehensiveincome", "consolidatedbalancesheets", "consolidatedstatementsofcashflows",
        ],
        "anchors": ["营业收入", "营业成本", "营业利润", "netincome", "netsales", "totalrevenue", "operatingincome"],
    },
    "cashflow": {
        "start": [
            "合并现金流量表", "合并及公司现金流量表", "合并及母公司现金流量表",
            "consolidatedstatementsofcashflows", "consolidatedcashflowstatements",
        ],
        "end": [
            "母公司现金流量表", "公司现金流量表", "现金流量表（母公司）",
            "合并所有者权益变动表", "合并股东权益变动表", "所有者权益变动表", "股东权益变动表",
            "notestoconsolidated", "notestoconsolidatedfinancialstatements",
        ],
        "anchors": ["经营活动", "operatingactivities", "investingactivities"],
    },
}

_UNIT_RE = re.compile(
    r"(?:单位\s*[：:]\s*(?:人民币|港币|港元|美元|欧元|日元|英镑)?|金额单位为\s*(?:人民币|港币|港元|美元|欧元)?|[（(]\s*(?:人民币|港币|港元|美元|欧元)\s*)\s*(百万元|千元|万元|亿元|元)"
)
_EN_UNIT_RE = re.compile(
    r"(?:\bin\s+(?:(?:US\$|HK\$|RMB|CNY|USD|EUR|GBP|\$|€|£)\s*)?(billions|millions|thousands)\b|\b(billions|millions|thousands)\s+of\s+(?:dollars|us\s+dollars|euros|renminbi|rmb)\b)",
    re.I,
)
_EN_UNIT_MAP = {"thousands": "千元", "millions": "百万元", "billions": "十亿元"}
_TRAILING_NOTE_RES = [
    re.compile(r"(附注)?[一二三四五六七八九十]+[、\.．][\(（]?[\d\.]*[\)）]?[\d\.]*$"),
    re.compile(r"(?<=[\u4e00-\u9fa5])\d+(\.\d+)*$"),
]
_EN_DISAGG_STOP = {
    "from", "products", "product", "services", "service", "cost", "share", "shares",
    "basic", "diluted", "advertising", "other", "hardware", "software", "cloud",
}


@dataclass
class ExtractResult:
    values: Dict[str, dict] = field(default_factory=dict)
    unit: str = "元"
    currency: str = "CNY"
    sections: Dict[str, List[int]] = field(default_factory=dict)  # 报表 -> 页码（从 1 开始）
    checks: List[dict] = field(default_factory=list)
    section_texts: Dict[str, str] = field(default_factory=dict)

    def missing_keys(self) -> List[str]:
        return [k for k, v in self.values.items() if v.get("current") is None]


# ---------------------------------------------------------------------------
# 章节定位
# ---------------------------------------------------------------------------
def _compact(text: str) -> str:
    return re.sub(r"\s+", "", text or "")


_HEADING_PREFIX_RE = re.compile(r"^(?:[\d一二三四五六七八九十]+[、\.．]|（[\d一二三四五六七八九十]+）|20\d{2}年度?)+")
_SPACED_PAREN_NUM_RE = re.compile(r"([\(（])\s*([-－]?\d[\d,，\.]*)\s*([\)）])")


def _is_heading(line: str, keywords: Sequence[str]) -> bool:
    # 过滤目录页点状引导线（如 “合并资产负债表 ....... 112”）
    if "……" in line or "...." in line or "···" in line:
        return False
    c = _compact(line).replace("(", "（").replace(")", "）").lower()
    c = _HEADING_PREFIX_RE.sub("", c)
    return any(c.startswith(k) and len(c) <= len(k) + 25 for k in keywords)


def find_section_pages(pages: List[str], statement: str, max_pages: int = 8) -> List[int]:
    """返回某张合并报表所在的页下标列表（从 0 开始）。"""
    rule = SECTION_RULES[statement]
    start = None
    for i, text in enumerate(pages):
        if not any(_is_heading(line, rule["start"]) for line in text.split("\n")):
            continue
        nearby = _compact(text + (pages[i + 1] if i + 1 < len(pages) else "")).lower()
        if any(a in nearby for a in rule["anchors"]):
            start = i
            break
    if start is None:
        return []
    end = min(start + max_pages - 1, len(pages) - 1)
    for j in range(start, min(start + max_pages, len(pages))):
        lines = pages[j].split("\n")
        if j == start:
            # 起始页：结束标题需出现在起始标题之后
            idx = next((n for n, l in enumerate(lines) if _is_heading(l, rule["start"])), 0)
            lines = lines[idx + 1:]
        if any(_is_heading(l, rule["end"]) for l in lines):
            end = j
            break
    return list(range(start, end + 1))


def _cut_section_text(texts: List[str], statement: str) -> List[str]:
    """拼接章节页文本，只保留起始标题之后、结束标题之前的行。"""
    rule = SECTION_RULES[statement]
    lines: List[str] = []
    for t in texts:
        lines.extend((t or "").split("\n"))
    start = next((n for n, l in enumerate(lines) if _is_heading(l, rule["start"])), 0)
    lines = lines[start + 1:]
    end = next((n for n, l in enumerate(lines) if _is_heading(l, rule["end"])), len(lines))
    return lines[:end]


# ---------------------------------------------------------------------------
# 行解析与科目匹配
# ---------------------------------------------------------------------------
def _pick_period_amounts(amounts: List[Optional[float]]) -> Tuple[Optional[float], Optional[float]]:
    """从行内金额序列提取 (本期, 上期)，过滤附注列遗留的 '—'(None) 或小数点附注编号(如 7.1、5.12)。"""
    cleaned = list(amounts)
    if len(cleaned) >= 3:
        # 情况 1：附注列为 '—' 导致首位多出一个 None
        if cleaned[0] is None and cleaned[1] is not None and cleaned[2] is not None:
            cleaned = cleaned[1:]
        # 情况 2：附注列为 '7.1' / '16.3' 被误判为小额正数
        elif (
            cleaned[0] is not None
            and 0 < cleaned[0] < 100
            and cleaned[1] is not None
            and abs(cleaned[1]) >= 1000
            and cleaned[2] is not None
        ):
            cleaned = cleaned[1:]
    cur = cleaned[0] if len(cleaned) > 0 else None
    prev = cleaned[1] if len(cleaned) > 1 else None
    return cur, prev


def split_line(line: str) -> Tuple[List[str], List[Optional[float]]]:
    """把一行拆为（科目名 token 列表，金额列表）。金额中的“—”记为 None。"""
    line = _SPACED_PAREN_NUM_RE.sub(r"\1\2\3", line)
    tokens = line.split()
    if tokens and is_amount_token(tokens[0]):
        # 纯数字行：科目名在上一行（长科目名被换行）
        return [], [parse_number(t) if is_amount_token(t) else None
                    for t in tokens if is_amount_token(t) or is_empty_token(t)]
    idx = None
    for n, t in enumerate(tokens):
        if n > 0 and (is_amount_token(t) or is_empty_token(t)):
            # 科目名内部夹杂的 "/"（如 “净增加 / （减少）额”）后面紧跟非金额文字，不作为金额起始
            if t.strip() == "/" and n + 1 < len(tokens) and not is_amount_token(tokens[n + 1]) and not is_empty_token(tokens[n + 1]):
                continue
            idx = n
            break
    if idx is None:
        return tokens, []
    label = tokens[:idx]
    amounts: List[Optional[float]] = []
    for t in tokens[idx:]:
        if is_amount_token(t):
            amounts.append(parse_number(t))
        elif is_empty_token(t):
            amounts.append(None)
    return label, amounts


def match_label(label_tokens: Sequence[str], statement: str, min_tokens: int = 1) -> Optional[str]:
    alias_map = ALIAS_MAP[statement]
    lower_bound = max(1, min_tokens)
    for k in range(len(label_tokens), lower_bound - 1, -1):
        # 若缩短尾部 token，丢弃的是英文细分业务词（如 "from products" / "per share" / "at cost"），禁止截断误配主项
        if k < len(label_tokens):
            dropped = [re.sub(r"[^a-z]", "", str(tok).lower()) for tok in label_tokens[k:]]
            if any(w in _EN_DISAGG_STOP for w in dropped if w):
                continue
        name = normalize_name("".join(label_tokens[:k]))
        if not name:
            continue
        if name in alias_map:
            return alias_map[name]
        low = re.sub(r"[,'’\.\-]", "", name.lower())
        if low in alias_map:
            return alias_map[low]
        for r in _TRAILING_NOTE_RES:
            stripped = r.sub("", name)
            if stripped != name and stripped in alias_map:
                return alias_map[stripped]
    return None


def extract_from_lines(lines: List[str], statement: str) -> Dict[str, Tuple[Optional[float], Optional[float]]]:
    results: Dict[str, Tuple[Optional[float], Optional[float]]] = {}
    pending: List[str] = []
    skip_next = False
    for idx, raw in enumerate(lines):
        if skip_next:
            skip_next = False
            continue
        line = raw.strip()
        if not line:
            continue
        label, amounts = split_line(line)
        if not amounts:
            # 纯文字行：可能是被换行截断的长科目名，保留最近两行备用
            pending = (pending + [line])[-2:]
            continue
        # 候选科目名（优先匹配更完整的换行拼接名，且拼接时不允许丢弃当前行 label 防止被上行小标题误匹配）
        candidates: List[Tuple[List[str], int, bool]] = []
        if pending:
            for k in range(len(pending), 0, -1):
                p_part = pending[-k:]
                min_tok = (len(p_part) + 1) if label else 1
                candidates.append((p_part + label, min_tok, False))
        if idx + 1 < len(lines):
            nxt = lines[idx + 1].strip()
            if nxt and not split_line(nxt)[1]:
                if pending:
                    candidates.append((pending[-1:] + label + [nxt], len(pending[-1:]) + len(label) + 1, True))
                if label:
                    candidates.append((label + [nxt], len(label) + 1, True))
        if label:
            candidates.append((label, 1, False))
        key = None
        used_next = False
        for cand, min_tok, consumes_next in candidates:
            m = match_label(cand, statement, min_tokens=min_tok)
            if m and m not in results:
                key = m
                used_next = consumes_next
                break
        pending = []
        if used_next:
            skip_next = True
        if key and key not in results:
            results[key] = _pick_period_amounts(amounts)
    return results


def extract_from_tables(tables: List[List[List[Optional[str]]]], statement: str):
    rule = SECTION_RULES[statement]
    results: Dict[str, Tuple[Optional[float], Optional[float]]] = {}
    stop_all = False
    for table in tables:
        if stop_all:
            break
        for row in table:
            cells = [(c or "").replace("\n", "").strip() for c in row]
            row_joined = " ".join(c for c in cells if c)
            # 遇到母公司报表或其他章节结束标题即停止，防止母公司数据混入合并报表
            if row_joined and _is_heading(row_joined, rule["end"]):
                stop_all = True
                break
            label_idx = next((n for n, c in enumerate(cells) if c), None)
            if label_idx is None:
                continue
            key = match_label([cells[label_idx]], statement)
            if not key or key in results:
                continue
            amounts: List[Optional[float]] = []
            for c in cells[label_idx + 1:]:
                if is_amount_token(c):
                    amounts.append(parse_number(c))
                elif c and is_empty_token(c):
                    amounts.append(None)
            if amounts:
                results[key] = _pick_period_amounts(amounts)
    return results


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------
def extract_financials(pdf_path: str, page_texts: List[str]) -> ExtractResult:
    result = ExtractResult()
    for item in ITEMS:
        result.values[item.key] = {
            "name": item.name,
            "statement": item.statement,
            "current": None,
            "previous": None,
            "source": None,
            "page": None,
        }

    unit = None
    with pdfplumber.open(pdf_path) as pdf:
        for statement in SECTION_RULES:
            page_idx = find_section_pages(page_texts, statement)
            result.sections[statement] = [i + 1 for i in page_idx]
            if not page_idx:
                continue
            texts, page_line_map = [], []
            for i in page_idx:
                page = pdf.pages[i]
                pt = page.extract_text() or ""
                texts.append(pt)
                page_line_map.append((i + 1, pt))
            lines = _cut_section_text(texts, statement)
            section_text = "\n".join(lines)
            result.section_texts[statement] = section_text
            if unit is None:
                # 优先在已裁剪报表头部 20 行内识别单位和币种，避免被同页其他章节污染
                head_probe = "\n".join(lines[:20]) + "\n" + (texts[0][:1200] if texts else "")
                m = _UNIT_RE.search(head_probe)
                if m:
                    unit = m.group(1)
                else:
                    m_en = _EN_UNIT_RE.search(head_probe)
                    if m_en:
                        unit_word = (m_en.group(1) or m_en.group(2) or "").lower()
                        unit = _EN_UNIT_MAP.get(unit_word)
                # 独立识别币种（兼容 CNY / HKD / USD / EUR / GBP / JPY）
                if any(tok in head_probe for tok in ("人民币", "RMB", "CNY")):
                    result.currency = "CNY"
                elif any(tok in head_probe for tok in ("港币", "港元", "HK$", "HKD")):
                    result.currency = "HKD"
                elif any(tok in head_probe for tok in ("欧元", "EUR", "€")):
                    result.currency = "EUR"
                elif any(tok in head_probe for tok in ("英镑", "GBP", "£")):
                    result.currency = "GBP"
                elif any(tok in head_probe for tok in ("日元", "JPY", "¥")) and "人民币" not in head_probe:
                    result.currency = "JPY"
                elif any(tok in head_probe for tok in ("美元", "US$", "USD", "$")):
                    result.currency = "USD"

            def _find_item_page(key_name: str) -> Optional[int]:
                aliases = ITEM_BY_KEY[key_name].aliases
                for pno, ptext in page_line_map:
                    compact_p = _compact(ptext).lower()
                    if any(a.lower() in compact_p for a in aliases):
                        return pno
                return page_idx[0] + 1 if page_idx else None

            found = extract_from_lines(lines, statement)
            for key, (cur, prev) in found.items():
                result.values[key].update(current=cur, previous=prev, source="text", page=_find_item_page(key))

            # 仅在行提取仍有该报表缺失项时才惰性调用 pdfplumber.extract_tables()，兼顾补全与性能
            stmt_missing = [i.key for i in ITEMS if i.statement == statement and result.values[i.key]["current"] is None]
            if stmt_missing:
                tables = []
                for i in page_idx:
                    try:
                        tables.extend(pdf.pages[i].extract_tables())
                    except Exception:
                        pass
                for key, (cur, prev) in extract_from_tables(tables, statement).items():
                    v = result.values[key]
                    if v["current"] is None and cur is not None:
                        v.update(current=cur, previous=prev, source="table", page=_find_item_page(key))

    result.unit = unit or "元"
    multiplier = UNIT_MULTIPLIER.get(result.unit, 1)
    if multiplier != 1:
        for v in result.values.values():
            for f in ("current", "previous"):
                if v[f] is not None:
                    v[f] = v[f] * multiplier
    postprocess(result)
    return result


def _set_derived(values: Dict[str, dict], key: str, cur, prev) -> None:
    v = values[key]
    if v["current"] is None and cur is not None:
        v.update(current=cur, previous=prev, source="derived")


def postprocess(result: ExtractResult) -> None:
    v = result.values

    def get(k, f="current"):
        return v[k][f]

    # 营业收入 / 营业总收入 互补
    if get("revenue") is None and get("total_revenue") is not None:
        _set_derived(v, "revenue", get("total_revenue"), get("total_revenue", "previous"))
    if get("total_revenue") is None and get("revenue") is not None:
        _set_derived(v, "total_revenue", get("revenue"), get("revenue", "previous"))

    # 负债合计 = 流动负债 + 非流动负债
    def add(a, b):
        return a + b if a is not None and b is not None else None

    for f in ("current",):
        if get("total_liabilities", f) is None:
            _set_derived(
                v,
                "total_liabilities",
                add(get("current_liabilities"), get("non_current_liabilities")),
                add(get("current_liabilities", "previous"), get("non_current_liabilities", "previous")),
            )

    if get("total_assets") is None and get("total_liabilities") is not None and get("total_equity") is not None:
        _set_derived(
            v,
            "total_assets",
            add(get("total_liabilities"), get("total_equity")),
            add(get("total_liabilities", "previous"), get("total_equity", "previous")),
        )

    # 所有者权益合计 = 资产总计 - 负债合计；负债合计 = 资产总计 - 所有者权益合计
    def sub(a, b):
        return a - b if a is not None and b is not None else None

    if get("total_equity") is None:
        _set_derived(
            v,
            "total_equity",
            sub(get("total_assets"), get("total_liabilities")),
            sub(get("total_assets", "previous"), get("total_liabilities", "previous")),
        )
    if get("total_liabilities") is None and get("total_assets") is not None and get("total_equity") is not None:
        _set_derived(
            v,
            "total_liabilities",
            sub(get("total_assets"), get("total_equity")),
            sub(get("total_assets", "previous"), get("total_equity", "previous")),
        )
    if get("parent_equity") is None and get("total_equity") is not None:
        _set_derived(v, "parent_equity", get("total_equity"), get("total_equity", "previous"))

    # 统一正负号口径（兼容普华永道/毕马威/IFRS 括号列示负数成本、费用、资本开支与所得税）
    normalize_signs(v)

    # 合理性校验：会计恒等式
    result.checks = run_checks(v)


_POSITIVE_OUTFLOW_KEYS = ("operating_cost", "selling_expense", "admin_expense", "rd_expense", "interest_expense", "capex")


def normalize_signs(v: Dict[str, dict]) -> None:
    """将括号列示负数的成本/费用/资本开支及所得税费用统一规范为系统标准正号口径。"""
    for key in _POSITIVE_OUTFLOW_KEYS:
        if key not in v:
            continue
        for period in ("current", "previous"):
            val = v[key].get(period)
            if val is not None and val < 0:
                v[key][period] = abs(val)

    # 所得税费用符号校正：依据恒等式 净利润 = 利润总额 - 所得税费用 严格判定（不误伤真实所得税贷项）
    if all(k in v for k in ("total_profit", "net_profit", "income_tax")):
        for period in ("current", "previous"):
            tp = v["total_profit"].get(period)
            np = v["net_profit"].get(period)
            tax = v["income_tax"].get(period)
            if tp is None or np is None or tax is None or tax == 0:
                continue
            base = max(abs(tp), abs(np), 1.0)
            err_std = abs((tp - tax) - np)
            err_flip = abs((tp + tax) - np)
            if err_flip / base <= 0.015 and err_std / base > 0.02 and err_flip < err_std * 0.25:
                v["income_tax"][period] = -tax


def run_checks(v: Dict[str, dict]) -> List[dict]:
    checks = []

    def eval_close(a, b, tol=0.01):
        if a is None or b is None:
            return None, None
        base = max(abs(a), abs(b), 1.0)
        diff_pct = round(abs(a - b) / base * 100, 4)
        return diff_pct <= tol * 100, diff_pct

    rhs = (
        (v["total_liabilities"]["current"] or 0) + (v["total_equity"]["current"] or 0)
        if v["total_liabilities"]["current"] is not None and v["total_equity"]["current"] is not None
        else None
    )
    ok, dp = eval_close(v["total_assets"]["current"], rhs)
    checks.append({"name": "资产总计 = 负债合计 + 所有者权益合计", "passed": ok, "diff_pct": dp})

    ok, dp = None, None
    if v["total_profit"]["current"] is not None and v["income_tax"]["current"] is not None:
        ok, dp = eval_close(v["net_profit"]["current"], v["total_profit"]["current"] - v["income_tax"]["current"])
    checks.append({"name": "净利润 = 利润总额 - 所得税费用", "passed": ok, "diff_pct": dp})

    ok = None
    if v["current_assets"]["current"] is not None and v["total_assets"]["current"] is not None:
        ok = v["current_assets"]["current"] <= v["total_assets"]["current"]
    checks.append({"name": "流动资产合计 ≤ 资产总计", "passed": ok, "diff_pct": 0.0 if ok is True else None})
    return checks


def apply_llm_values(result: ExtractResult, llm_values: Dict[str, dict]) -> None:
    """把大模型补充提取的结果写入（仅填补缺失项）。大模型读取的是原文，金额单位与原文一致，需要换算。"""
    multiplier = UNIT_MULTIPLIER.get(result.unit, 1)
    for key, val in (llm_values or {}).items():
        if key not in result.values or result.values[key]["current"] is not None:
            continue
        cur = parse_number(val.get("current")) if isinstance(val, dict) else parse_number(val)
        prev = parse_number(val.get("previous")) if isinstance(val, dict) else None
        if cur is not None:
            prev = prev * multiplier if prev is not None else None
            result.values[key].update(current=cur * multiplier, previous=prev, source="llm")
    postprocess(result)


def item_name(key: str) -> str:
    return ITEM_BY_KEY[key].name
