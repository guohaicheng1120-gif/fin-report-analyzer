"""PDF 原文单页渲染与关键词高亮溯源服务。

基于 pypdfium2 渲染高清单页图像，结合 pdfplumber 词块坐标对引用关键词进行半透明荧光标注，
让前端点击任意“第 XX 页”页码引用时，能够直接滑出财报原件页面进行可视化核验。
"""
import base64
import io
import logging
import re
import threading
from collections import OrderedDict
from typing import List, Optional, Tuple

import jieba
import pdfplumber
import pypdfium2 as pdfium
from PIL import Image, ImageDraw

logger = logging.getLogger(__name__)
jieba.setLogLevel(60)

# 仅在精确匹配 0 命中时用于拆词兜底：严格过滤泛用高频词，防止“服务/业务/公司”等误标整页
_GENERIC_STOPWORDS = {
    "服务", "业务", "产品", "货物", "公司", "集团", "股份", "有限", "企业", "客户",
    "收入", "支出", "成本", "费用", "金额", "合计", "总计", "其他", "主要", "相关",
    "销售", "采购", "提供", "接受", "劳务", "商品", "项目", "系统", "技术", "平台",
    "管理", "信息", "中国", "国家", "发展", "经营", "年度", "报告", "本期", "上期",
}

_CACHE_SIZE = 24
_CACHE: "OrderedDict[Tuple[str, int, str], dict]" = OrderedDict()
_LOCK = threading.Lock()


def _extract_keywords(query: str) -> List[str]:
    if not query:
        return []
    # 按空白、括号、标点切分，保留有意义的中文/数字词条
    parts = [p.strip() for p in re.split(r"[\s,，。；;：:（）()、|/]+", query) if len(p.strip()) >= 2]
    # 去掉常见无信息词
    stop = {"亿元", "万元", "本期", "上期", "合计", "同比", "增长", "下降"}
    seen = set()
    out = []
    for p in parts:
        if p in stop or p in seen:
            continue
        seen.add(p)
        out.append(p)
    return out[:6]


def _clean_text(s: str) -> str:
    return re.sub(r"\s+", "", s or "").lower()


def _match_words_in_group(group_words: List[dict], kw_low: str) -> List[Tuple[float, float, float, float]]:
    """在一组按顺序排列的词块内精确匹配连续子串 kw_low，只返回命中子串覆盖的词块坐标。"""
    spans: List[Tuple[int, int, dict]] = []
    joined_parts: List[str] = []
    pos = 0
    for w in group_words:
        t = _clean_text(w.get("text") or "")
        if not t:
            continue
        spans.append((pos, pos + len(t), w))
        joined_parts.append(t)
        pos += len(t)
    joined = "".join(joined_parts)
    if not joined or kw_low not in joined:
        return []

    boxes: List[Tuple[float, float, float, float]] = []
    start = 0
    while True:
        idx = joined.find(kw_low, start)
        if idx == -1:
            break
        end = idx + len(kw_low)
        for s0, s1, w in spans:
            if s1 > idx and s0 < end:
                boxes.append((float(w["x0"]), float(w["top"]), float(w["x1"]), float(w["bottom"])))
        start = end
    return boxes


def _extract_fallback_terms(kw_low: str) -> List[str]:
    """当完整关键词在页面无精确匹配时（如大模型概括词“AI智能体”对应原文“行业智能体”），提取高辨识度特征子词。"""
    # 1. 先按中英文边界切分（如 “ai智能体” -> “智能体” + “ai”，“5g定制网” -> “定制网” + “5g”），避免 jieba 把新词拆碎
    raw_candidates: List[str] = []
    for seg in re.findall(r"[\u4e00-\u9fff]{2,}|[a-z0-9]{2,}", kw_low):
        if seg != kw_low:
            raw_candidates.append(seg)
    # 2. 再补充 jieba 分词结果
    raw_candidates.extend(t.strip().lower() for t in jieba.lcut(kw_low) if t.strip())

    # 过滤掉纯符号与泛用停用词，优先保留更长的核心专有名词（如“智能体”“定制网”）
    specific = []
    seen = set()
    for t in sorted(raw_candidates, key=len, reverse=True):
        if t in seen or t == kw_low or t in _GENERIC_STOPWORDS or re.fullmatch(r"[\W_]+", t):
            continue
        if len(t) >= 2:
            seen.add(t)
            specific.append(t)
    # 若存在 3 字及以上中文专词（如“智能体”“定制网”），优先只用高辨识度长词，避免把满页普通 2 字词标黄
    long_cn = [t for t in specific if not t.isascii() and len(t) >= 3]
    if long_cn:
        return long_cn[:2]
    return specific[:2]


def _find_highlight_boxes(pdf_bytes: bytes, page_no: int, keywords: List[str]) -> Tuple[str, List[Tuple[float, float, float, float]], Tuple[float, float]]:
    """使用 pdfplumber 精准定位关键词边界框（支持表格跨行折行单元格，杜绝 2 字泛词误标）。"""
    text = ""
    boxes: List[Tuple[float, float, float, float]] = []
    page_dims = (595.0, 842.0)
    try:
        with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
            if page_no < 1 or page_no > len(pdf.pages):
                return text, boxes, page_dims
            page = pdf.pages[page_no - 1]
            page_dims = (float(page.width or 595.0), float(page.height or 842.0))
            text = (page.extract_text() or "").strip()
            if not keywords:
                return text, boxes, page_dims

            words = page.extract_words(keep_blank_chars=False, use_text_flow=True) or []
            lines = page.extract_text_lines() or []

            # 预先识别页面表格单元格，解决窄列内多行折行（如“互联网应/用渠道服/务收入”）
            cell_word_groups: List[List[dict]] = []
            try:
                for tbl in page.find_tables() or []:
                    for cell in tbl.cells or []:
                        cx0, ctop, cx1, cbot = cell
                        in_cell = [
                            w for w in words
                            if ((float(w["x0"]) + float(w["x1"])) / 2.0) >= cx0 - 2
                            and ((float(w["x0"]) + float(w["x1"])) / 2.0) <= cx1 + 2
                            and ((float(w["top"]) + float(w["bottom"])) / 2.0) >= ctop - 2
                            and ((float(w["top"]) + float(w["bottom"])) / 2.0) <= cbot + 2
                        ]
                        if in_cell:
                            in_cell.sort(key=lambda w: (round(float(w["top"]) / 4), float(w["x0"])))
                            cell_word_groups.append(in_cell)
            except Exception:
                pass

            seen_boxes = set()

            def _add_box(b: Tuple[float, float, float, float]):
                key = (round(b[0], 1), round(b[1], 1), round(b[2], 1), round(b[3], 1))
                if key not in seen_boxes:
                    seen_boxes.add(key)
                    boxes.append(b)

            for kw in keywords:
                kw_low = _clean_text(kw)
                if len(kw_low) < 2:
                    continue
                matched_this_kw = False

                # 1. 单词精确包含匹配（最快）
                for w in words:
                    if kw_low in _clean_text(w.get("text") or ""):
                        _add_box((float(w["x0"]), float(w["top"]), float(w["x1"]), float(w["bottom"])))
                        matched_this_kw = True

                # 2. 表格单元格内跨行拼接精确匹配（解决窄单元格文字折行，不误标其它行的“服务”等短词）
                if not matched_this_kw and cell_word_groups:
                    for grp in cell_word_groups:
                        cell_boxes = _match_words_in_group(grp, kw_low)
                        if cell_boxes:
                            for b in cell_boxes:
                                _add_box(b)
                            matched_this_kw = True

                # 3. 整行文本精确匹配（正文段落或无框线表格）
                if not matched_this_kw:
                    for ln in lines:
                        if kw_low in _clean_text(ln.get("text") or ""):
                            _add_box((float(ln["x0"]), float(ln["top"]), float(ln["x1"]), float(ln["bottom"])))
                            matched_this_kw = True

                # 4. 跨行正文连续词流精确匹配（不跨页、不拆碎为泛用短词）
                if not matched_this_kw and words:
                    flow_boxes = _match_words_in_group(words, kw_low)
                    if flow_boxes:
                        for b in flow_boxes:
                            _add_box(b)
                        matched_this_kw = True

                # 5. 智能特征词兜底：仅当完整词 0 命中时触发（例如大模型概括名“AI智能体”对应原文“行业智能体”）
                if not matched_this_kw:
                    for sub_kw in _extract_fallback_terms(kw_low):
                        sub_hit = False
                        for w in words:
                            if sub_kw in _clean_text(w.get("text") or ""):
                                _add_box((float(w["x0"]), float(w["top"]), float(w["x1"]), float(w["bottom"])))
                                sub_hit = True
                        if not sub_hit and cell_word_groups:
                            for grp in cell_word_groups:
                                for b in _match_words_in_group(grp, sub_kw):
                                    _add_box(b)
                                    sub_hit = True
                        if not sub_hit:
                            for ln in lines:
                                if sub_kw in _clean_text(ln.get("text") or ""):
                                    _add_box((float(ln["x0"]), float(ln["top"]), float(ln["x1"]), float(ln["bottom"])))
                                    sub_hit = True
                        if sub_hit:
                            break
    except Exception as e:
        logger.warning("pdfplumber 提取单页坐标失败（第 %s 页）：%s", page_no, e)
    return text, boxes[:30], page_dims


_PDFIUM_LOCK = threading.Lock()


def evict_cache(storage_key: str) -> None:
    """删除报告时清理对应 storage_key 的预览缓存，释放内存。"""
    if not storage_key:
        return
    with _LOCK:
        stale = [k for k in _CACHE if k[0] == storage_key]
        for k in stale:
            _CACHE.pop(k, None)


def render_page_preview_lazy(
    storage_key: str,
    pdf_loader,
    page_no: int,
    query: str = "",
    scale: float = 1.6,
) -> dict:
    """先查 LRU 缓存，未命中时再调用 pdf_loader() 读取存储，避免重复加载数十 MB PDF。"""
    norm_q = (query or "").strip()[:80]
    cache_key = (storage_key, page_no, norm_q)
    with _LOCK:
        if cache_key in _CACHE:
            _CACHE.move_to_end(cache_key)
            return _CACHE[cache_key]
    pdf_bytes = pdf_loader()
    return render_page_preview(storage_key, pdf_bytes, page_no, query=norm_q, scale=scale)


def render_page_preview(
    storage_key: str,
    pdf_bytes: bytes,
    page_no: int,
    query: str = "",
    scale: float = 1.6,
) -> dict:
    """渲染指定 PDF 页（从 1 开始）并返回 base64 PNG + 文本 + 高亮匹配数。"""
    norm_q = (query or "").strip()[:80]
    cache_key = (storage_key, page_no, norm_q)
    with _LOCK:
        if cache_key in _CACHE:
            _CACHE.move_to_end(cache_key)
            return _CACHE[cache_key]

    # PDFium C++ 引擎非线程安全，必须串行化渲染并严格按 bitmap -> page -> doc 逆序关闭
    with _PDFIUM_LOCK:
        doc = pdfium.PdfDocument(pdf_bytes)
        try:
            page_count = len(doc)
            if page_no < 1 or page_no > page_count:
                raise ValueError(f"页码超出范围（有效范围：1 ~ {page_count}）")
            page = doc[page_no - 1]
            try:
                bitmap = page.render(scale=scale)
                try:
                    img: Image.Image = bitmap.to_pil().convert("RGBA")
                finally:
                    bitmap.close()
            finally:
                page.close()
        finally:
            doc.close()

    keywords = _extract_keywords(norm_q)
    text, boxes, (pw, ph) = _find_highlight_boxes(pdf_bytes, page_no, keywords)

    if boxes and pw > 0 and ph > 0:
        overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        sx = img.width / pw
        sy = img.height / ph
        for x0, top, x1, bottom in boxes:
            rect = (
                max(0, x0 * sx - 3),
                max(0, top * sy - 2),
                min(img.width, x1 * sx + 3),
                min(img.height, bottom * sy + 2),
            )
            draw.rectangle(rect, fill=(254, 240, 138, 125), outline=(217, 119, 6, 210), width=2)
        img = Image.alpha_composite(img, overlay)

    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG", optimize=True)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")

    result = {
        "page": page_no,
        "page_count": page_count,
        "query": norm_q,
        "keywords": keywords,
        "match_count": len(boxes),
        "text": text,
        "image_data_url": f"data:image/png;base64,{b64}",
    }

    with _LOCK:
        _CACHE[cache_key] = result
        while len(_CACHE) > _CACHE_SIZE:
            _CACHE.popitem(last=False)
    return result
