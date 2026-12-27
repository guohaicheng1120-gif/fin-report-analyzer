"""巨潮资讯网（cninfo.com.cn）上市公司检索与年度报告自动获取服务。

支持全量 A 股（6000+ 只）本地内存缓存 + 多策略模糊检索：
1. 代码 / 简称 / 拼音首字母精确与子串匹配
2. 俗称与常用简称别名映射（如：宁王、招行、中移动、中芯、茅台酒等）
3. 行业热词模糊推荐（如：白酒、新能源、通信/运营商、芯片/半导体、银行、家电、医药、汽车等）
4. 自动去除“集团/有限公司/股份/年报/财报”等冗余后缀
5. 不连续子序列匹配（如：“贵茅”→贵州茅台、“中电”→中国电信）
6. 错别字字符相似度容错纠偏（如：“贵洲茅台”→贵州茅台、“宁得时代”→宁德时代）
"""
import difflib
import logging
import re
import threading
import time
from datetime import datetime
from typing import Dict, List, Optional, Tuple

import httpx

logger = logging.getLogger(__name__)

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Referer": "http://www.cninfo.com.cn/",
}

_EXCLUDE_WORDS = ("摘要", "英文", "取消", "更正公告", "补充公告", "修订说明", "问询函")
_YEAR_RE = re.compile(r"(20\d{2})\s*年?\s*年度报告")
_SUFFIX_RE = re.compile(r"(股份有限公司|有限责任公司|有限公司|集团有限公司|集团|股份|公司|年度报告|年报|季报|财报|股票|a股)+$", re.I)

# 高频 A 股俗称 / 习惯简称 -> 股票代码
_ALIASES: Dict[str, str] = {
    "宁王": "300750",
    "宁德": "300750",
    "茅王": "600519",
    "茅子": "600519",
    "茅台": "600519",
    "茅台酒": "600519",
    "五粮": "000858",
    "招行": "600036",
    "工行": "601398",
    "宇宙行": "601398",
    "建行": "601939",
    "农行": "601288",
    "中行": "601988",
    "交行": "601328",
    "邮储": "601658",
    "兴业": "601166",
    "中移动": "600941",
    "移动": "600941",
    "中电信": "601728",
    "电信": "601728",
    "中联通": "600050",
    "联通": "600050",
    "中石油": "601857",
    "中石化": "600028",
    "中海油": "600938",
    "中免": "601888",
    "中芯": "688981",
    "京东方": "000725",
    "格力": "000651",
    "美的": "000333",
    "海尔": "600690",
    "海康": "002415",
    "迈瑞": "300760",
    "药明": "603259",
    "恒瑞": "600276",
    "平安": "601318",
    "国寿": "601628",
    "东财": "300059",
    "顺丰": "002352",
    "隆基": "601012",
    "阳光": "300274",
    "伊利": "600887",
    "海天": "603288",
    "比亚迪": "002594",
    "byd": "002594",
    "三一": "600031",
    "福耀": "600660",
    "万华": "600309",
    "立讯": "002475",
    "紫金": "601899",
    "讯飞": "002230",
    "寒武纪": "688256",
    "金山": "688111",
    "中兴": "000063",
    "中微": "688012",
    "北方华创": "002371",
}

# 常见行业 / 主题模糊词 -> 代表性 A 股代码
_INDUSTRY_TOPICS: Dict[str, List[str]] = {
    "白酒": ["600519", "000858", "000568", "600809", "002304", "000596"],
    "酒": ["600519", "000858", "000568", "600809", "600600"],
    "通信": ["600941", "601728", "600050", "000063", "600498", "300308"],
    "运营商": ["600941", "601728", "600050"],
    "新能源": ["300750", "002594", "300274", "601012", "002460", "300014"],
    "电池": ["300750", "002594", "300014", "002074", "300207"],
    "汽车": ["002594", "601633", "600104", "000625", "601127", "601238"],
    "芯片": ["688981", "688256", "002371", "688012", "603501", "688041"],
    "半导体": ["688981", "002371", "688012", "688041", "603501", "688256"],
    "银行": ["600036", "601398", "601939", "601288", "601988", "000001"],
    "保险": ["601318", "601628", "601601", "601319", "601336"],
    "券商": ["600030", "300059", "601211", "601688", "600837"],
    "家电": ["000333", "000651", "600690", "000921", "002032"],
    "医药": ["600276", "300760", "603259", "000538", "600436", "300015"],
    "医疗": ["300760", "300015", "688271", "600276", "603259"],
    "乳业": ["600887", "600597", "002946"],
    "消费": ["600519", "000858", "600887", "603288", "601888", "000333"],
    "光伏": ["601012", "300274", "600438", "688223", "002459"],
    "ai": ["688256", "002230", "688111", "300308", "000977", "688041"],
    "人工智能": ["688256", "002230", "688111", "300308", "000977", "688041"],
    "算力": ["300308", "601138", "000977", "688041", "688256", "300502"],
    "石油": ["601857", "600028", "600938"],
    "有色": ["601899", "603993", "601600", "002460"],
    "黄金": ["601899", "600547", "600489", "000975"],
    "快递": ["002352", "600233", "002120", "002468"],
}

# 全量 A 股股票列表内存缓存（24 小时 TTL）
_STOCK_CACHE_TTL = 24 * 3600
_STOCK_LOCK = threading.Lock()
_STOCK_CACHE: List[dict] = []
_STOCK_CACHE_TS: float = 0.0


def _client(timeout: float = 20.0) -> httpx.Client:
    return httpx.Client(timeout=timeout, trust_env=False, headers=_HEADERS, follow_redirects=True)


def _column_for_code(code: str) -> str:
    # 6xxxxx 上交所；0xxxxx/3xxxxx 深交所；8xxxxx/4xxxxx/9xxxxx 北交所
    if code.startswith("6"):
        return "sse"
    if code.startswith(("0", "3")):
        return "szse"
    return "bj"


def _load_all_stocks() -> List[dict]:
    """从巨潮资讯拉取并缓存全量 A 股列表（~6000+ 只，内存仅约 1MB），失败时返回已有缓存。"""
    global _STOCK_CACHE, _STOCK_CACHE_TS
    now = time.time()
    with _STOCK_LOCK:
        if _STOCK_CACHE and (now - _STOCK_CACHE_TS) < _STOCK_CACHE_TTL:
            return _STOCK_CACHE

    try:
        with _client(10.0) as client:
            resp = client.get("http://www.cninfo.com.cn/new/data/szse_stock.json")
            resp.raise_for_status()
            raw_list = (resp.json() or {}).get("stockList") or []
        parsed = []
        seen = set()
        for item in raw_list:
            if item.get("category") != "A股":
                continue
            code = str(item.get("code") or "").strip()
            if len(code) != 6 or not code.isdigit() or code in seen:
                continue
            seen.add(code)
            name = (item.get("zwjc") or code).strip()
            pinyin = (item.get("pinyin") or "").strip().lower()
            parsed.append({
                "code": code,
                "name": name,
                "name_low": name.lower(),
                "org_id": item.get("orgId") or "",
                "pinyin": pinyin,
                "exchange": _column_for_code(code),
            })
        if parsed:
            with _STOCK_LOCK:
                _STOCK_CACHE = parsed
                _STOCK_CACHE_TS = now
            return parsed
    except Exception as e:
        logger.warning("拉取巨潮全量 A 股列表失败，将降级使用在线接口：%s", e)

    with _STOCK_LOCK:
        return _STOCK_CACHE


def _is_subsequence(needle: str, haystack: str) -> bool:
    if not needle or len(needle) > len(haystack):
        return False
    it = iter(haystack)
    return all(ch in it for ch in needle)


def _normalize_query(raw: str) -> Tuple[str, str]:
    """返回 (基础清洗词, 去除冗余后缀后的核心词)。"""
    base = re.sub(r"[\s\-_（）()【】\[\],，。；;]+", "", (raw or "").strip()).lower()
    stripped = _SUFFIX_RE.sub("", base).strip()
    return base, (stripped if len(stripped) >= 2 else base)


def fuzzy_search_in_list(stocks: List[dict], keyword: str, limit: int = 10) -> List[dict]:
    """在全量股票列表中执行多策略模糊匹配与相似度排序。"""
    raw = (keyword or "").strip()
    if not raw or not stocks:
        return []

    base, core = _normalize_query(raw)
    tokens = [t.lower() for t in re.split(r"[\s,，/]+", raw) if t.strip()]
    by_code = {s["code"]: s for s in stocks}

    scored: Dict[str, Tuple[float, str, dict]] = {}

    def _offer(s: dict, score: float, hint: str):
        prev = scored.get(s["code"])
        if prev is None or score > prev[0]:
            scored[s["code"]] = (score, hint, s)

    # 1. 俗称 / 别名命中
    for q in (base, core):
        alias_code = _ALIASES.get(q)
        if alias_code and alias_code in by_code:
            _offer(by_code[alias_code], 98.0, "别名匹配")

    # 2. 行业 / 主题热词推荐
    for q in (base, core):
        topic_codes = _INDUSTRY_TOPICS.get(q)
        if topic_codes:
            for rank, c in enumerate(topic_codes):
                if c in by_code:
                    _offer(by_code[c], 92.0 - rank * 0.5, f"行业推荐·{raw}")

    # 3. 逐只股票多维度打分（代码 / 简称 / 拼音 / 子序列 / 错别字容错）
    is_ascii = core.isascii()
    q_chars = set(core)
    q_len = len(core)

    for s in stocks:
        code = s["code"]
        name = s["name_low"]
        py = s["pinyin"]

        # 精确命中
        if core == code or core == name or (is_ascii and core == py):
            _offer(s, 100.0, "精确匹配")
            continue

        # 前缀 / 子串命中
        if code.startswith(core):
            _offer(s, 95.0 - len(code) * 0.1, "代码匹配")
            continue
        if core in code:
            _offer(s, 86.0, "代码包含")
            continue
        if name.startswith(core):
            _offer(s, 94.0 - (len(name) - q_len) * 0.3, "简称前缀")
            continue
        if core in name:
            _offer(s, 88.0 - (len(name) - q_len) * 0.3, "模糊包含")
            continue
        if is_ascii and py:
            if py.startswith(core):
                _offer(s, 90.0 - (len(py) - q_len) * 0.3, "拼音前缀")
                continue
            if core in py:
                _offer(s, 82.0, "拼音包含")
                continue

        # 反向包含（用户输入了更长品牌名，如“贵州茅台酒”包含“贵州茅台”）
        if not is_ascii and len(name) >= 2 and name in base:
            _offer(s, 91.0 + len(name) * 0.5, "名称识别")
            continue

        # 多空格关键词全部命中（如 “中国 电信”）
        if len(tokens) >= 2 and all((t in name or t in code or (py and t in py)) for t in tokens):
            _offer(s, 87.0, "多词匹配")
            continue

        # 不连续子序列（如 “贵茅” -> 贵州茅台、“中电” -> 中国电信）
        if q_len >= 2 and _is_subsequence(core, name):
            _offer(s, 76.0 - (len(name) - q_len) * 0.5, "跳字模糊")
            continue
        if is_ascii and q_len >= 2 and py and _is_subsequence(core, py):
            _offer(s, 72.0 - (len(py) - q_len) * 0.5, "拼音模糊")
            continue

        # 中文错别字容错（如 “贵洲茅台” -> 贵州茅台，“宁得时代” -> 宁德时代）
        if not is_ascii and q_len >= 2:
            overlap = len(q_chars & set(name))
            min_need = 1 if q_len == 2 else max(2, q_len - 2)
            if overlap >= min_need:
                ratio = difflib.SequenceMatcher(None, core, name).ratio()
                if ratio >= 0.5:
                    _offer(s, 50.0 + ratio * 25.0 + overlap * 2.0, "容错纠偏")

    ranked = sorted(scored.values(), key=lambda x: (-x[0], x[2]["code"]))[:limit]
    return [
        {
            "code": s["code"],
            "name": s["name"],
            "org_id": s["org_id"],
            "pinyin": s["pinyin"],
            "exchange": s["exchange"],
            "match_hint": hint,
        }
        for _, hint, s in ranked
    ]


def _remote_top_search(keyword: str, limit: int = 10) -> List[dict]:
    with _client(12.0) as client:
        resp = client.post(
            "http://www.cninfo.com.cn/new/information/topSearch/query",
            data={"keyWord": keyword, "maxNum": str(min(max(limit, 1), 20))},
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
            "match_hint": "在线检索",
        })
    return out


def search_stocks(keyword: str, limit: int = 10) -> List[dict]:
    """按股票代码、简称、拼音、俗称、行业热词或错别字模糊检索 A 股上市公司。"""
    kw = (keyword or "").strip()
    if not kw:
        return []
    limit = min(max(limit, 1), 20)

    # 优先使用 6000+ 全量 A 股内存模糊引擎（毫秒级响应、支持错别字/别名/行业词/跳字）
    stocks = _load_all_stocks()
    if stocks:
        hits = fuzzy_search_in_list(stocks, kw, limit=limit)
        if hits:
            return hits

    # 兜底回退到巨潮在线 topSearch 接口
    _, core = _normalize_query(kw)
    return _remote_top_search(core or kw, limit=limit)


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
        pub_date = ""
        if isinstance(ts, (int, float)) and ts > 0:
            try:
                pub_date = datetime.fromtimestamp(ts / 1000).strftime("%Y-%m-%d")
            except (OSError, OverflowError, ValueError):
                pub_date = ""
        results.append({
            "announcement_id": str(a.get("announcementId") or f"{code}_{year}"),
            "code": code,
            "company_name": a.get("secName") or "",
            "year": year,
            "title": title,
            "publish_date": pub_date,
            "adjunct_url": adj,
            "pdf_url": "https://static.cninfo.com.cn/" + adj.lstrip("/"),
        })
        if len(results) >= limit:
            break
    results.sort(key=lambda x: x["year"], reverse=True)
    return results


def download_pdf(adjunct_url: str, max_bytes: Optional[int] = None) -> bytes:
    """从巨潮静态文件服务器下载年报 PDF 字节流。"""
    from ..config import settings

    limit_bytes = max_bytes if max_bytes is not None else max(settings.max_upload_mb, 60) * 1024 * 1024
    clean = (adjunct_url or "").lstrip("/")
    if not clean.startswith("finalpage/") or ".." in clean or "\\" in clean:
        raise ValueError("非法的巨潮公告 PDF 路径")
    url = "https://static.cninfo.com.cn/" + clean
    with _client(60.0) as client:
        with client.stream("GET", url) as resp:
            resp.raise_for_status()
            clen = resp.headers.get("content-length")
            if clen and clen.isdigit() and int(clen) > limit_bytes:
                raise ValueError(f"年报文件超过大小限制（{round(int(clen) / 1024 / 1024, 1)} MB > {limit_bytes // 1024 // 1024} MB）")
            chunks = []
            total = 0
            for b in resp.iter_bytes(chunk_size=131072):
                total += len(b)
                if total > limit_bytes:
                    raise ValueError("年报文件超过大小限制")
                chunks.append(b)
            data = b"".join(chunks)
    if not data.startswith(b"%PDF"):
        raise ValueError("下载内容不是有效的 PDF 文件")
    return data
