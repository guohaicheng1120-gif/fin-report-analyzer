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

import pdfplumber
import pypdfium2 as pdfium
from PIL import Image, ImageDraw

logger = logging.getLogger(__name__)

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


def _find_highlight_boxes(pdf_bytes: bytes, page_no: int, keywords: List[str]) -> Tuple[str, List[Tuple[float, float, float, float]], Tuple[float, float]]:
    """使用 pdfplumber 提取该页纯文本与关键词边界框（PDF 坐标）。"""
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
            if keywords:
                words = page.extract_words(keep_blank_chars=False, use_text_flow=True) or []
                for kw in keywords:
                    kw_low = kw.lower()
                    for w in words:
                        wtext = (w.get("text") or "").lower()
                        if kw_low in wtext or (len(kw_low) >= 4 and wtext and wtext in kw_low and len(wtext) >= 2):
                            boxes.append((float(w["x0"]), float(w["top"]), float(w["x1"]), float(w["bottom"])))
                # 若整词未命中（如中文无空格连续排布），按行文本回退定位
                if not boxes:
                    lines = page.extract_text_lines() or []
                    for kw in keywords:
                        kw_low = kw.lower()
                        for ln in lines:
                            if kw_low in (ln.get("text") or "").lower():
                                boxes.append((float(ln["x0"]), float(ln["top"]), float(ln["x1"]), float(ln["bottom"])))
    except Exception as e:
        logger.warning("pdfplumber 提取单页坐标失败（第 %s 页）：%s", page_no, e)
    return text, boxes[:30], page_dims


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

    doc = pdfium.PdfDocument(pdf_bytes)
    try:
        page_count = len(doc)
        if page_no < 1 or page_no > page_count:
            raise ValueError(f"页码超出范围（有效范围：1 ~ {page_count}）")
        page = doc[page_no - 1]
        bitmap = page.render(scale=scale)
        img: Image.Image = bitmap.to_pil().convert("RGBA")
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
