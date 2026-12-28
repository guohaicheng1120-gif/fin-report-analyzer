"""文本与数字处理工具函数。"""
import math
import re
from typing import Dict, Optional, Tuple

_EMPTY_TOKENS = {"", "-", "—", "--", "–", "－", "——", "/", "不适用", "nan", "none", "n/a", "nil"}
_AMOUNT_RE = re.compile(r"^(?:US\$|HK\$|\$)?[\(（]?[-－]?(?:US\$|HK\$|\$)?\d[\d,，]*(\.\d+)?[\)）]?$", re.I)
_CTRL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")

UNIT_MULTIPLIER = {"元": 1, "千元": 1e3, "万元": 1e4, "百万元": 1e6, "亿元": 1e8, "十亿元": 1e9}

CURRENCY_UNITS: Dict[str, Tuple[str, str, str]] = {
    "CNY": ("亿元", "万元", "元"),
    "USD": ("亿美元", "万美元", "美元"),
    "HKD": ("亿港元", "万港元", "港元"),
    "EUR": ("亿欧元", "万欧元", "欧元"),
    "TWD": ("亿新台币", "万新台币", "新台币"),
    "JPY": ("亿日元", "万日元", "日元"),
    "GBP": ("亿英镑", "万英镑", "英镑"),
    "DKK": ("亿丹麦克朗", "万丹麦克朗", "丹麦克朗"),
}


def currency_unit_tuple(currency: Optional[str] = "CNY") -> Tuple[str, str, str]:
    cur = (currency or "CNY").upper()
    return CURRENCY_UNITS.get(cur, (f"亿{cur}", f"万{cur}", cur))


def currency_yi_unit(currency: Optional[str] = "CNY") -> str:
    return currency_unit_tuple(currency)[0]


def is_empty_token(token: str) -> bool:
    return token.strip().lower() in _EMPTY_TOKENS


def is_amount_token(token: str) -> bool:
    """判断是否为金额：要求带千分位逗号或小数点，避免把“附注编号”误认为金额。"""
    t = token.strip()
    if not _AMOUNT_RE.match(t):
        return False
    return ("," in t) or ("，" in t) or ("." in t)


def parse_number(text) -> Optional[float]:
    """把 '1,234.56' / '(1,234.56)' / '(-1,234.56)' / '-1,234.56' / '—' 转为 float 或 None。"""
    if text is None or isinstance(text, bool):
        return None
    if isinstance(text, (int, float)):
        v = float(text)
        return v if math.isfinite(v) else None
    s = str(text).strip().replace(" ", "").replace("\n", "").replace("\u3000", "")
    if s.lower() in _EMPTY_TOKENS:
        return None
    s = re.sub(r"^(?:US\$|HK\$|\$)", "", s, flags=re.I)
    negative = False
    if (s.startswith("(") and s.endswith(")")) or (s.startswith("（") and s.endswith("）")):
        negative = True
        s = s[1:-1]
    s = re.sub(r"^(?:US\$|HK\$|\$)", "", s, flags=re.I)
    s = s.replace(",", "").replace("，", "").replace("－", "-")
    try:
        value = float(s)
    except ValueError:
        return None
    if not math.isfinite(value):
        return None
    return -abs(value) if negative else value


_PAREN_RE = re.compile(r"（[^（）]*）")
_PREFIX_PATTERNS = [
    re.compile(r"^[一二三四五六七八九十]+[、\.．]"),
    re.compile(r"^（[一二三四五六七八九十\d]+）"),
    re.compile(r"^\d+[\.、．]"),
    re.compile(r"^(其中|加|减)[:：]"),
]


def normalize_name(text: str) -> str:
    """标准化报表科目名称：去空白、去编号前缀、去括号说明。"""
    s = str(text or "")
    s = re.sub(r"\s+", "", s)
    s = s.replace("(", "（").replace(")", "）").replace(":", "：")
    # 括号可能嵌套，例如 “净利润（净亏损以“－”号填列）”
    for _ in range(3):
        s = _PAREN_RE.sub("", s)
    s = re.sub(r"（[^）]*$", "", s)  # 换行导致的未闭合括号，如“四、利润总额（亏损总额以“－”号”
    changed = True
    while changed:
        changed = False
        for p in _PREFIX_PATTERNS:
            new = p.sub("", s)
            if new != s:
                s, changed = new, True
    return s.strip("：:")


def clean_text(text: str) -> str:
    text = _CTRL_CHAR_RE.sub("", text or "")
    text = text.replace("\r", "\n").replace("\u3000", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n", text)
    return text.strip()
