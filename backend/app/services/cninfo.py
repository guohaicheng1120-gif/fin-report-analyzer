"""巨潮资讯网（cninfo.com.cn）上市公司检索与年度报告自动获取服务。"""
import re
from datetime import datetime
from typing import List

import httpx

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Referer": "http://www.cninfo.com.cn/",
}

_EXCLUDE_WORDS = ("摘要", "英文", "取消", "更正公告", "补充公告", "修订说明", "问询函")
_YEAR_RE = re.compile(r"(20\d{2})\s*年\s*年度报告")


def _client(timeout: float = 20.0) -> httpx.Client:
    return httpx.Client(timeout=timeout, trust_env=False, headers=_HEADERS, follow_redirects=True)


def _column_for_code(code: str) -> str:
    # 6xxxxx 上交所；0xxxxx/3xxxxx 深交所；8xxxxx/4xxxxx/9xxxxx 北交所
    if code.startswith("6"):
        return "sse"
    if code.startswith(("0", "3")):
        return "szse"
    return "bj"


def search_stocks(keyword: str, limit: int = 10) -> List[dict]:
    """按股票代码、简称或拼音检索 A 股上市公司。"""
    kw = (keyword or "").strip()
    if not kw:
        return []
    with _client(12.0) as client:
        resp = client.post(
            "http://www.cninfo.com.cn/new/information/topSearch/query",
            data={"keyWord": kw, "maxNum": str(min(max(limit, 1), 20))},
        )
        resp.raise_for_status()
        raw = resp.json() or []

    out = []
    for item in raw:
        if item.get("category") != "A股":
            continue
        code = str(item.get("code") or "")
        if len(code) != 6 or not code.isdigit():
            continue
        out.append({
            "code": code,
            "name": item.get("zwjc") or code,
            "org_id": item.get("orgId") or "",
            "pinyin": item.get("pinyin") or "",
            "exchange": _column_for_code(code),
        })
    return out


def list_annual_reports(code: str, org_id: str, limit: int = 6) -> List[dict]:
    """查询指定上市公司最近若干年度的正式年度报告 PDF 列表。"""
    column = _column_for_code(code)
    payload = {
        "pageNum": 1,
        "pageSize": 30,
        "column": column,
        "tabName": "fulltext",
        "plate": "",
        "stock": f"{code},{org_id}",
        "searchkey": "",
        "secid": "",
        "category": "category_ndbg_szsh",
        "trade": "",
        "seDate": "",
        "sortName": "",
        "sortType": "",
        "isHLtitle": "false",
    }
    with _client(15.0) as client:
        resp = client.post("http://www.cninfo.com.cn/new/hisAnnouncement/query", data=payload)
        resp.raise_for_status()
        anns = (resp.json() or {}).get("announcements") or []

    seen_years = set()
    results = []
    for a in anns:
        title = re.sub(r"</?em>", "", a.get("announcementTitle") or "").strip()
        if any(w in title for w in _EXCLUDE_WORDS):
            continue
        if "年度报告" not in title:
            continue
        m = _YEAR_RE.search(title)
        year = int(m.group(1)) if m else None
        if not year or year in seen_years:
            continue
        adj = a.get("adjunctUrl") or ""
        if not adj.lower().endswith(".pdf"):
            continue
        seen_years.add(year)
        ts = a.get("announcementTime")
        pub_date = datetime.fromtimestamp(ts / 1000).strftime("%Y-%m-%d") if ts else ""
        results.append({
            "announcement_id": str(a.get("announcementId") or f"{code}_{year}"),
            "code": code,
            "company_name": a.get("secName") or "",
            "year": year,
            "title": title,
            "publish_date": pub_date,
            "adjunct_url": adj,
            "pdf_url": "http://static.cninfo.com.cn/" + adj.lstrip("/"),
        })
        if len(results) >= limit:
            break
    results.sort(key=lambda x: x["year"], reverse=True)
    return results


def download_pdf(adjunct_url: str, max_bytes: int = 60 * 1024 * 1024) -> bytes:
    """从巨潮静态文件服务器下载年报 PDF 字节流。"""
    clean = adjunct_url.lstrip("/")
    if not clean.startswith("finalpage/") or ".." in clean:
        raise ValueError("非法的巨潮公告 PDF 路径")
    url = "http://static.cninfo.com.cn/" + clean
    with _client(60.0) as client:
        resp = client.get(url)
        resp.raise_for_status()
        data = resp.content
    if len(data) > max_bytes:
        raise ValueError("年报文件超过大小限制")
    if not data.startswith(b"%PDF"):
        raise ValueError("下载内容不是有效的 PDF 文件")
    return data
