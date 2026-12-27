"""PDF 读取：pypdfium2 快速提取全文文本（用于定位章节与 RAG），并识别公司基本信息。"""
import re
from dataclasses import dataclass, field
from typing import List, Optional

import pypdfium2 as pdfium

from .utils import clean_text


@dataclass
class ParsedDocument:
    pages: List[str] = field(default_factory=list)  # 每页文本，下标 0 对应第 1 页
    company_name: Optional[str] = None  # 证券简称
    full_name: Optional[str] = None  # 公司全称
    stock_code: Optional[str] = None
    year: Optional[int] = None

    @property
    def page_count(self) -> int:
        return len(self.pages)


def read_pages(path: str) -> List[str]:
    pdf = pdfium.PdfDocument(path)
    pages = []
    try:
        for i in range(len(pdf)):
            page = pdf[i]
            try:
                textpage = page.get_textpage()
                try:
                    pages.append(clean_text(textpage.get_text_bounded()))
                finally:
                    textpage.close()
            finally:
                page.close()
    finally:
        pdf.close()
    return pages


_YEAR_PATTERNS = [
    re.compile(r"(20\d{2})\s*年\s*年\s*度\s*报\s*告"),
    re.compile(r"(20\d{2})\s*年度报告"),
    re.compile(r"(20\d{2})\s*年\s*度\s*报\s*告"),
    re.compile(r"(20\d{2})\s*年\s*(?:第[一二三]季度|半年度)\s*报\s*告"),
    re.compile(r"(?:fiscal\s+year\s+ended|year\s+ended)[^\n]{0,40}?(20\d{2})", re.I),
    re.compile(r"(?:annual\s+report|form\s+10-k|form\s+20-f)[^\n]{0,30}?(20\d{2})", re.I),
    re.compile(r"(20\d{2})\s+(?:annual\s+report|form\s+10-k)", re.I),
]
_CODE_RE = re.compile(r"(?:股票代码|证券代码|公司代码|A股代码)\s*[：:]?\s*(\d{6})")
_EN_TICKER_RE = re.compile(r"(?:Trading\s+Symbol(?:\(s\))?|NASDAQ|NYSE)\s*[:：]?\s*([A-Z]{1,5})\b")
_EN_TICKER_STOP = {"INC", "LLC", "PLC", "LTD", "CORP", "THE", "AND", "FOR", "CLASS", "STOCK"}
_SHORT_RE = re.compile(r"(?:股票简称|证券简称|公司简称|A股简称)\s*[：:]?\s*([\u4e00-\u9fa5A-Za-z0-9\*]{2,12})")
_SHORT_STOP = {"股票代码", "证券代码", "公司代码", "变更前", "上市交易所", "股票上市", "交易所", "股票种类", "不适用"}
_FULL_RE = re.compile(r"([\u4e00-\u9fa5（）()]{2,40}?(?:股份有限公司|集团有限公司|有限责任公司|有限公司))")
_EN_CORP_RE = re.compile(r"\b([A-Z][A-Za-z0-9&,\.\- ]{2,50}?(?:Inc\.|Corporation|Corp\.|Limited|Ltd\.|PLC|Company))\b")


def detect_meta(doc: ParsedDocument) -> None:
    head = "\n".join(doc.pages[:15])
    for p in _YEAR_PATTERNS:
        m = p.search(head)
        if m:
            doc.year = int(m.group(1))
            break
    m = _CODE_RE.search(head)
    if m:
        doc.stock_code = m.group(1)
    else:
        for m_en in _EN_TICKER_RE.finditer("\n".join(doc.pages[:4])):
            cand = m_en.group(1)
            if cand not in _EN_TICKER_STOP:
                doc.stock_code = cand
                break
    for m in _SHORT_RE.finditer(head):
        cand = m.group(1).strip()
        if cand and not any(sw in cand for sw in _SHORT_STOP):
            doc.company_name = cand
            break
    m = _FULL_RE.search("\n".join(doc.pages[:2]))
    if m:
        doc.full_name = m.group(1)
    elif not doc.company_name:
        m_corp = _EN_CORP_RE.search("\n".join(doc.pages[:3]))
        if m_corp:
            doc.full_name = m_corp.group(1).strip()
    if not doc.company_name and doc.full_name:
        doc.company_name = doc.full_name


def parse_document(path: str) -> ParsedDocument:
    doc = ParsedDocument(pages=read_pages(path))
    detect_meta(doc)
    return doc
