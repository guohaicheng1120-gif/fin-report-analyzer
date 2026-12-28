"""大语言模型服务：智能分析报告生成、缺失科目补充提取、财报问答。

使用 OpenAI 兼容接口，DeepSeek / 通义千问(DashScope 兼容模式) / Kimi 等只需修改 base_url 与 model。
未配置 API Key 时自动降级为基于规则的模板报告，保证系统可用。
"""
import json
import logging
import re
import threading
from typing import Dict, List, Optional

from ..config import settings
from ..parser.items import ITEM_BY_KEY

logger = logging.getLogger(__name__)
_CLIENT_LOCK = threading.Lock()
_CLIENT_CACHE: Dict[tuple, object] = {}


def is_configured() -> bool:
    return bool(settings.llm_api_key)


def _client(timeout: Optional[int] = None):
    eff_timeout = int(timeout or settings.llm_timeout or 90)
    sig = (settings.llm_api_key, settings.llm_base_url, eff_timeout)
    with _CLIENT_LOCK:
        cli = _CLIENT_CACHE.get(sig)
        if cli is None:
            from openai import OpenAI

            cli = OpenAI(
                api_key=settings.llm_api_key,
                base_url=settings.llm_base_url,
                timeout=eff_timeout,
                max_retries=1,
            )
            if len(_CLIENT_CACHE) > 4:
                _CLIENT_CACHE.clear()
            _CLIENT_CACHE[sig] = cli
        return cli


def chat(messages: List[dict], temperature: float = 0.3, max_tokens: int = 2500) -> str:
    resp = _client().chat.completions.create(
        model=settings.llm_model, messages=messages, temperature=temperature, max_tokens=max_tokens
    )
    if not resp or not getattr(resp, "choices", None):
        raise ValueError("大模型返回空结果（choices 为空）")
    msg = getattr(resp.choices[0], "message", None)
    return (getattr(msg, "content", None) or "").strip()


# ---------------------------------------------------------------------------
# 数据格式化
# ---------------------------------------------------------------------------
_CUR_UNIT = {
    "CNY": ("亿元", "万元", "元"),
    "USD": ("亿美元", "万美元", "美元"),
    "HKD": ("亿港元", "万港元", "港元"),
    "EUR": ("亿欧元", "万欧元", "欧元"),
    "TWD": ("亿新台币", "万新台币", "新台币"),
    "JPY": ("亿日元", "万日元", "日元"),
    "GBP": ("亿英镑", "万英镑", "英镑"),
    "DKK": ("亿丹麦克朗", "万丹麦克朗", "丹麦克朗"),
}


def fmt_amount(v: Optional[float], currency: str = "CNY") -> str:
    if v is None:
        return "—"
    cur = (currency or "CNY").upper()
    u_yi, u_wan, u_base = _CUR_UNIT.get(cur, (f"亿{cur}", f"万{cur}", cur))
    if abs(v) >= 1e8:
        return f"{v / 1e8:.2f}{u_yi}"
    if abs(v) >= 1e4:
        return f"{v / 1e4:.2f}{u_wan}"
    return f"{v:.2f}{u_base}"


def fmt_indicator(v: Optional[float], unit: str) -> str:
    if v is None:
        return "—"
    return f"{v:.2f}{unit}"


def build_data_summary(meta: dict, financials: Dict[str, dict], indicators: List[dict], risks: List[dict]) -> str:
    currency = (meta.get("currency") or "CNY").upper()
    cur_note = f"，报告币种：{currency}" if currency != "CNY" else ""
    lines = [f"公司：{meta.get('company_name') or '未知'}（{meta.get('stock_code') or '—'}），报告期：{meta.get('year') or '—'}年度{cur_note}"]
    lines.append("\n【主要财务数据】（本期 / 上期）")
    for key, v in financials.items():
        if v.get("current") is None:
            continue
        pg = f"（第{v['page']}页）" if v.get("page") else ""
        lines.append(f"- {v['name']}{pg}：{fmt_amount(v['current'], currency)} / {fmt_amount(v.get('previous'), currency)}")
    lines.append("\n【财务指标】（本期 / 上期）")
    for row in indicators:
        if row.get("value") is None:
            continue
        lines.append(
            f"- [{row['category_name']}] {row['name']}：{fmt_indicator(row['value'], row['unit'])}"
            f" / {fmt_indicator(row.get('previous'), row['unit'])}"
        )
    if risks:
        lines.append("\n【规则引擎识别的风险信号】")
        for r in risks:
            lines.append(f"- ({r['level']}) {r['title']}：{r['detail']}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 智能分析报告（支持多专业视角 + SSE 流式输出 + 防幻觉核验）
# ---------------------------------------------------------------------------
PERSPECTIVES = {
    "investor": {
        "label": "稳健价值投资者视角",
        "system": (
            "你是一名资深的证券分析师和注册会计师，站在稳健价值投资者视角解读上市公司年度报告。"
            "重点关注商业护城河、ROE 驱动质量、盈利含金量与长期估值安全边际。"
            "请严格依据用户提供的财务数据和原文摘录进行分析，不得编造数据；数据缺失时请明确说明。"
        ),
        "focus": "重点评价盈利护城河、ROE 杜邦质量、现金流含金量与长期价值判断。",
    },
    "credit": {
        "label": "银行信贷与风控审计视角",
        "system": (
            "你是一名严谨的商业银行授信审批官与资深审计师，站在债权人与风控视角审查上市公司年报。"
            "重点关注偿债覆盖能力、短期流动性、有息负债与利息保障、应收账款/存货异常及现金流造血能力。"
            "请严格依据用户提供的财务数据和原文摘录进行分析，不得编造数据。"
        ),
        "focus": "重点审查资产负债结构、短长期偿债安全垫、Altman Z'' 财务安全度、回款与存货风险以及授信结论。",
    },
    "growth": {
        "label": "成长股行业研究员视角",
        "system": (
            "你是一名敏锐的买方成长股行业研究员，重点剖析上市公司的成长动能、产品结构升级、研发投入转化与经营杠杆弹性。"
            "请严格依据用户提供的财务数据和原文摘录进行分析，不得编造数据。"
        ),
        "focus": "重点分析营收与利润增速质量、主营产品与新业务增长引擎、研发费用与毛利率趋势以及未来成长空间。",
    },
    "plain": {
        "label": "小白大白话决策视角",
        "system": (
            "你是一位极其擅长用大白话给普通投资新手讲清一家上市公司的理财顾问。"
            "严禁堆砌晦涩财务黑话；凡提到任何财务比率（如 ROE、毛利率、净现比、负债率），必须顺手用生活化比喻翻译成普通人一听就懂的话，"
            "并且明确给出结构化的参考判断与买前注意事项，同时客观保留关键数值和原文页码便于核验。"
        ),
        "focus": "用通俗大白话回答：公司靠什么赚钱、赚钱能力强不强、赚到的钱是不是真进兜里了、欠债安不安全、买之前要避哪些坑、适合哪类普通人关注。",
    },
}

ANALYSIS_SYSTEM = PERSPECTIVES["investor"]["system"]

PLAIN_ANALYSIS_PROMPT = """请用【普通小白也能一分钟看懂的大白话】，为下面这家公司写一份通俗决策参考解读。

{summary}

【年报原文摘录】
{excerpts}

要求：
1. 使用 Markdown 格式，严格按以下 4 个接地气的板块展开：
   ## 一、一句话结论：这是一家什么样的公司？
   （用大白话讲清它卖什么赚钱、今年赚了多少营业收入和净利润，并标注原文页码如（第12页））
   ## 二、普通人最关心的 3 个核心问题
   - **赚钱厉不厉害？**（把 ROE、毛利率、净利率翻译成“每 100 块生意/股东本钱能净赚几块”）
   - **赚的钱是不是真金白银？**（用经营现金流和净利润对比，说明是不是“真钱进兜”还是“纸面富贵”）
   - **欠债安不安全？**（结合资产负债率说明还债压力大不大）
   ## 三、买前必看的「加分项」与「避坑点」
   （分别用列表写 2~3 条最实在的亮点与风险隐患，并注明原文页码）
   ## 四、决策参考建议（适合谁关注？）
   （明确说明更适合稳健吃息、成长观察还是建议先观望避坑，80~120 字）
2. 金额保持与给定数据一致的货币单位并保留两位小数（如 1688.38 亿元 / 34.40%），确保真实可核查。
3. 严禁编造数据，总字数控制在 550~850 字，亲切清晰，末尾注明“仅供学习与决策参考，不构成直接投资建议”。"""

ANALYSIS_PROMPT = """请根据以下资料，从【{perspective_label}】撰写一份该公司年度财务分析报告。
分析侧重点：{perspective_focus}

{summary}

【年报原文摘录】
{excerpts}

要求：
1. 使用 Markdown 格式，包含以下章节：
   ## 一、经营概况与盈利可持续性（主营业务、收入与利润变化及原因、利润与现金流匹配情况）
   ## 二、财务状况评价与杜邦拆解（分别从盈利能力、成长能力、偿债能力、营运能力、现金流质量五个方面，引用具体指标数值并结合杜邦分解说明 ROE 驱动因素）
   ## 三、风险提示（结合风险信号与原文，列出 3~5 条主要风险）
   ## 四、总结（100 字以内的总体基本面判断）
2. 所有引用的核心财务数据与原文论据必须标注来源页码，例如（第58页），确保结论可核查。
3. 引用数字时保留两位小数，金额保持与所给财务数据一致的货币单位（人民币用“亿元”，美元用“亿美元”）。
4. 若年报原文为英文（如美股 10-K/20-F），请全部用专业流畅的中文撰写分析结论，并标注英文原文页码。
5. 总字数控制在 600~900 字，语言精炼、重点突出。
6. 本报告仅供学习研究，不构成投资建议，请在末尾注明。"""


def _build_analysis_messages(
    meta: dict,
    financials: Dict[str, dict],
    indicators: List[dict],
    risks: List[dict],
    excerpts: List[dict],
    perspective: str = "investor",
) -> List[dict]:
    p = PERSPECTIVES.get(perspective) or PERSPECTIVES["investor"]
    summary = build_data_summary(meta, financials, indicators, risks)
    excerpt_text = "\n\n".join(f"[第{e['page']}页] {e['content']}" for e in excerpts)[:2800]
    if perspective == "plain":
        user_content = PLAIN_ANALYSIS_PROMPT.format(
            summary=summary,
            excerpts=excerpt_text or "（无）",
        )
    else:
        user_content = ANALYSIS_PROMPT.format(
            perspective_label=p["label"],
            perspective_focus=p["focus"],
            summary=summary,
            excerpts=excerpt_text or "（无）",
        )
    return [
        {"role": "system", "content": p["system"]},
        {"role": "user", "content": user_content},
    ]


def generate_analysis(
    meta: dict,
    financials: Dict[str, dict],
    indicators: List[dict],
    risks: List[dict],
    excerpts: List[dict],
    perspective: str = "investor",
) -> str:
    if not is_configured():
        return template_analysis(meta, indicators, risks, note="（当前未配置大语言模型 API Key，以下为规则引擎自动生成的报告。）")
    messages = _build_analysis_messages(meta, financials, indicators, risks, excerpts, perspective=perspective)
    return chat(messages, temperature=0.3, max_tokens=1300)


def stream_generate_analysis(
    meta: dict,
    financials: Dict[str, dict],
    indicators: List[dict],
    risks: List[dict],
    excerpts: List[dict],
    perspective: str = "investor",
):
    """流式生成智能分析报告，用于 SSE 实时打字机展示。"""
    if not is_configured():
        fallback = template_analysis(
            meta,
            indicators,
            risks,
            note="（当前未配置大语言模型 API Key，以下为规则引擎自动生成的报告。）",
            perspective=perspective,
        )
        for i in range(0, len(fallback), 32):
            yield fallback[i:i + 32]
        return
    messages = _build_analysis_messages(meta, financials, indicators, risks, excerpts, perspective=perspective)
    with _client().chat.completions.create(
        model=settings.llm_model, messages=messages, temperature=0.3, max_tokens=1800, stream=True
    ) as stream:
        for chunk in stream:
            if not getattr(chunk, "choices", None):
                continue
            delta = getattr(getattr(chunk.choices[0], "delta", None), "content", None)
            if delta:
                yield delta


def verify_analysis_citations(
    markdown: Optional[str],
    financials: Optional[Dict[str, dict]],
    indicators: Optional[List[dict]],
    page_count: Optional[int],
    currency: str = "CNY",
) -> dict:
    """确定性防幻觉核验器：校验报告中的页码引用合法性与核心金额/指标数值一致性（支持多币种）。"""
    text = (markdown or "").strip()
    if not text:
        return {
            "status": "unverified",
            "total_page_citations": 0,
            "valid_page_citations": 0,
            "invalid_pages": [],
            "checked_metrics": 0,
            "matched_metrics": 0,
            "pass_rate": None,
            "summary": "尚未生成分析报告。",
            "details": [],
        }

    # 1. 校验页码引用（支持 第58页 / P58 / p.58）
    cited_pages = [int(m) for m in re.findall(r"(?:第\s*(\d{1,4})\s*页|\b[Pp]\.?\s*(\d{1,4})\b)", text) for m in m if m]
    unique_pages = sorted(set(cited_pages))
    if page_count and page_count > 0:
        invalid_pages = [p for p in unique_pages if p < 1 or p > page_count]
    else:
        invalid_pages = [p for p in unique_pages if p < 1]
    valid_pages = [p for p in unique_pages if p not in invalid_pages]

    # 2. 校验核心财务金额与百分比指标（扫描所有出现位置，避开“上期/同比/增长/下降”对比数值误报）
    fin_items = financials or {}
    ind_map = {x.get("key"): x.get("value") for x in (indicators or []) if isinstance(x, dict)}
    cur_code = (currency or "CNY").upper()
    u_yi = _CUR_UNIT.get(cur_code, (f"亿{cur_code}", f"万{cur_code}", cur_code))[0]
    yi_pat = r"([-+]?\d[\d,]*(?:\.\d+)?)\s*(亿元|亿美元|亿港元|亿欧元|亿新台币|亿日元|亿英镑|亿丹麦克朗|亿)"
    pct_pat = r"([-+]?\d+(?:\.\d+)?)\s*(%)"
    rev_cur = (fin_items.get("revenue") or {}).get("current")
    if rev_cur is None:
        rev_cur = (fin_items.get("total_revenue") or {}).get("current")

    checks_spec = [
        ("营业收入", rev_cur, "yi", r"营业收入"),
        ("净利润", (fin_items.get("net_profit") or {}).get("current"), "yi", r"(?<!归母)(?<!扣非)(?<!股东的)(?<!所有者的)净利润"),
        ("归母净利润", (fin_items.get("parent_net_profit") or {}).get("current"), "yi", r"(?:归母净利润|归属于母公司(?:所有者|股东)的净利润)"),
        ("经营现金流", (fin_items.get("operating_cash_flow") or {}).get("current"), "yi", r"经营(?:活动)?现金流(?:量净额)?"),
        ("ROE", ind_map.get("roe"), "pct", r"(?:ROE|净资产收益率)"),
        ("毛利率", ind_map.get("gross_margin"), "pct", r"毛利率"),
        ("资产负债率", ind_map.get("debt_ratio"), "pct", r"资产负债率"),
    ]
    _CLAUSE_STOP_RE = re.compile(
        r"[。；;\n]|营业收入|(?:归母|扣非)?净利润|归属于母公司(?:所有者|股东)的净利润|经营(?:活动)?现金流|ROE|净资产收益率|毛利率|资产负债率"
    )
    _SKIP_CTX = ("上期", "上年", "去年", "同比", "增长", "下降", "减少", "提升", "扩大", "收窄", "变动")
    _TARGET_RE = re.compile(r"(?:增长至|增至|升至|降至|回落至|达到|至)\s*$")

    details = []
    checked_metrics = 0
    matched_metrics = 0
    for label, truth, kind, anchor_pat in checks_spec:
        if truth is None:
            continue
        expected = round(truth / 1e8, 2) if kind == "yi" else round(float(truth), 2)
        unit = u_yi if kind == "yi" else "%"
        tol = max(abs(expected) * 0.05, 0.5 if kind == "yi" else 0.8)
        num_pat = yi_pat if kind == "yi" else pct_pat

        candidates = []
        for am in re.finditer(anchor_pat, text):
            raw_tail = text[am.end():am.end() + 48]
            # 截断到句末或下一个指标词前，避免跨指标串值
            stop_m = _CLAUSE_STOP_RE.search(raw_tail)
            # 允许 "净资产收益率 (ROE)" 紧跟同义简称而不提前截断
            if stop_m and label == "ROE" and stop_m.group(0) in ("ROE", "净资产收益率") and stop_m.start() <= 6:
                stop_m = _CLAUSE_STOP_RE.search(raw_tail, stop_m.end())
            clause = raw_tail[:stop_m.start()] if stop_m else raw_tail
            for nm in re.finditer(num_pat, clause):
                sub_ctx = clause[max(0, nm.start() - 10):nm.start()]
                # "增长至 1,000 亿元" 是本期目标值，不跳过；"上期 900 亿元" / "同比增长 10%" 跳过
                if not _TARGET_RE.search(sub_ctx) and any(w in sub_ctx for w in _SKIP_CTX):
                    continue
                cited_val = float(nm.group(1).replace(",", ""))
                if cited_val > 0 and expected < 0 and ("亏损" in sub_ctx or "负" in sub_ctx):
                    cited_val = -cited_val
                matched_unit = nm.group(2)
                unit_ok = True
                if kind == "yi":
                    if matched_unit != "亿" and matched_unit != u_yi:
                        unit_ok = False
                ok = unit_ok and (abs(cited_val - expected) <= tol)
                candidates.append((ok, cited_val, matched_unit))

        if not candidates:
            continue
        # 若文中有多处提及，任一处本期口径精确匹配即判通过，否则报告首个偏差
        chosen = next((c for c in candidates if c[0]), candidates[0])
        ok, cited_val, cited_unit = chosen
        checked_metrics += 1
        if ok:
            matched_metrics += 1
        details.append({
            "metric": label,
            "cited": f"{cited_val:.2f}{cited_unit}",
            "expected": f"{expected:.2f}{unit}",
            "matched": ok,
        })

    total_checks = len(unique_pages) + checked_metrics
    total_passed = len(valid_pages) + matched_metrics
    pass_rate = round(total_passed / total_checks * 100, 1) if total_checks > 0 else None

    if total_checks == 0:
        status = "unverified"
        summary = "报告未包含可自动核验的页码或核心数值引用。"
    elif not invalid_pages and matched_metrics == checked_metrics:
        status = "verified"
        summary = f"已核验 {len(valid_pages)} 处页码引用与 {matched_metrics}/{checked_metrics} 项核心财务指标，全部一致。"
    else:
        status = "warning"
        summary = f"页码有效 {len(valid_pages)}/{len(unique_pages)}，核心指标一致 {matched_metrics}/{checked_metrics}，请结合原文复核。"

    return {
        "status": status,
        "total_page_citations": len(unique_pages),
        "valid_page_citations": len(valid_pages),
        "invalid_pages": invalid_pages,
        "checked_metrics": checked_metrics,
        "matched_metrics": matched_metrics,
        "pass_rate": pass_rate,
        "summary": summary,
        "details": details,
    }


def template_analysis(meta: dict, indicators: List[dict], risks: List[dict], note: str = "", perspective: str = "investor") -> str:
    if perspective == "plain":
        imap = {r.get("key"): r.get("value") for r in indicators if isinstance(r, dict)}
        name = meta.get("company_name") or "该公司"
        roe = imap.get("roe")
        nm = imap.get("net_margin")
        ctp = imap.get("cash_to_profit")
        dr = imap.get("debt_ratio")
        high_r = [r for r in risks if isinstance(r, dict) and r.get("level") == "high"]
        out = [f"# {name}（{meta.get('year') or ''}）小白大白话决策速读", ""]
        if note:
            out += [f"> {note}", ""]
        out += ["## 一、普通人最关心的 3 个核心问题", ""]
        if roe is not None:
            out.append(f"- **赚钱能力**：股东每投入 100 元本钱，一年大约净赚 **{roe:.2f} 元**（ROE {roe:.2f}%，净利率 {f'{nm:.2f}%' if nm is not None else '—'}）。")
        if ctp is not None:
            out.append(f"- **现金含金量**：账面每赚 1 元净利润，实际收回 **{ctp:.2f} 元**真金白银（{'回款非常扎实' if ctp >= 0.9 else '部分利润仍在应收或存货中'}）。")
        if dr is not None:
            out.append(f"- **负债压力**：总家底里有 **{dr:.2f}%** 是借来的（{'债担较轻，安全性高' if dr <= 50 else '杠杆中等，需结合现金流观察' if dr <= 68 else '负债偏重，需警惕偿债压力'}）。")
        out += ["", "## 二、买前排雷提示", ""]
        if risks:
            for r in risks[:5]:
                out.append(f"- **{r.get('title', '')}**：{r.get('detail', '')}")
        else:
            out.append("- 规则引擎未扫描出明显异常财务风险信号。")
        out += ["", "## 三、一句话决策参考", ""]
        if high_r:
            out.append(f"- 当前检出 **{len(high_r)} 项高危风险信号**，建议新手先谨慎观望、逐条核查上方排雷项，切忌盲目买入。")
        elif roe is not None and roe >= 15 and (ctp is None or ctp >= 0.8):
            out.append("- 基本面赚钱能力突出、现金流较扎实，属于质地较好的白马特征，可结合「估值与行业对比」页判断当前价格是否划算后再决定。")
        else:
            out.append("- 基本面表现中规中矩，建议多结合「盈利可持续性」与「多公司横向对比」挑选同行业更稳健的龙头标的。")
        out += ["", "---", "*本解读基于公开财报量化规则生成，仅供学习与决策参考，不构成直接投资建议。*"]
        return "\n".join(out)

    by_cat: Dict[str, List[dict]] = {}
    for row in indicators:
        if isinstance(row, dict):
            by_cat.setdefault(row.get("category_name") or "核心指标", []).append(row)
    name = meta.get("company_name") or "该公司"
    out = [f"# {name} {meta.get('year') or ''} 年度财务分析报告", ""]
    if note:
        out += [f"> {note}", ""]
    out += ["## 一、财务指标概览", ""]
    for cat, rows in by_cat.items():
        out.append(f"**{cat}**：")
        for r in rows:
            if r.get("value") is not None:
                unit = r.get("unit") or ""
                out.append(f"- {r.get('name') or r.get('key', '')}：{fmt_indicator(r['value'], unit)}（上期 {fmt_indicator(r.get('previous'), unit)}）")
        out.append("")
    out += ["## 二、风险提示", ""]
    if risks:
        level_name = {"high": "高", "medium": "中", "low": "低"}
        for r in risks:
            lv = level_name.get(r.get("level"), "低")
            out.append(f"- **[{lv}风险] {r.get('title', '')}**：{r.get('detail', '')}")
    else:
        out.append("- 规则引擎未识别出明显的财务风险信号。")
    out += ["", "---", "*本报告由系统自动生成，仅供学习研究，不构成投资建议。*"]
    return "\n".join(out)


# ---------------------------------------------------------------------------
# 缺失科目补充提取
# ---------------------------------------------------------------------------
EXTRACT_PROMPT = """以下是某上市公司年报中“{statement}”的文本（由 PDF 转换，排版可能错乱）：

{text}

请从中找出下列科目的本期金额和上期金额：{items}
以 JSON 格式输出，键为科目英文标识，值为 {{"current": 数字, "previous": 数字}}，金额保持原文单位，去掉千分位逗号；
找不到的科目值为 null。只输出 JSON，不要输出其他内容。
科目英文标识对照：{mapping}"""


def extract_missing_items(section_texts: Dict[str, str], missing: List[str]) -> Dict[str, dict]:
    if not is_configured() or not missing:
        return {}
    from ..parser.items import STATEMENT_NAMES

    result: Dict[str, dict] = {}
    by_statement: Dict[str, List[str]] = {}
    for key in missing:
        by_statement.setdefault(ITEM_BY_KEY[key].statement, []).append(key)
    for statement, keys in by_statement.items():
        text = section_texts.get(statement)
        if not text:
            continue
        mapping = "，".join(f"{k}={ITEM_BY_KEY[k].name}" for k in keys)
        snippet = text if len(text) <= 14000 else (text[:7000] + "\n...\n" + text[-7000:])
        prompt = EXTRACT_PROMPT.format(
            statement=STATEMENT_NAMES[statement], text=snippet,
            items="、".join(ITEM_BY_KEY[k].name for k in keys), mapping=mapping,
        )
        try:
            content = chat([{"role": "user", "content": prompt}], temperature=0, max_tokens=1000)
            m = re.search(r"\{.*\}", content, re.S)
            if m:
                data = json.loads(m.group(0))
                if isinstance(data, dict):
                    result.update({k: v for k, v in data.items() if k in keys and v is not None})
        except Exception as e:  # 补充提取失败不影响主流程
            logger.warning("LLM 补充提取失败：%s", e)
    return result


# ---------------------------------------------------------------------------
# 财报问答（RAG）
# ---------------------------------------------------------------------------
QA_SYSTEM = (
    "你是一名专业的财报分析助手。请依据提供的【财务数据】和【年报原文片段】回答用户问题。"
    "回答要求：1) 优先使用资料中的信息，引用原文时注明页码，例如（第12页）；"
    "2) 资料中没有的信息请明确说明“财报中未找到相关信息”，不要编造；"
    "3) 回答简洁清晰，必要时使用列表。"
)


def answer_question(summary: str, contexts: List[dict], question: str, history: Optional[List[dict]] = None) -> str:
    if not is_configured():
        if not contexts:
            return "当前未配置大语言模型，且未检索到相关原文。"
        parts = ["当前未配置大语言模型，以下为检索到的最相关原文片段：", ""]
        for c in contexts[:3]:
            parts.append(f"**第{c['page']}页**：{c['content'][:300]}…")
            parts.append("")
        return "\n".join(parts)
    ctx = "\n\n".join(f"[第{c['page']}页] {c['content']}" for c in contexts)
    messages = [{"role": "system", "content": QA_SYSTEM}]
    for h in (history or [])[-6:]:
        if h.get("role") in ("user", "assistant") and h.get("content"):
            messages.append({"role": h["role"], "content": h["content"][:2000]})
    messages.append({
        "role": "user",
        "content": f"【财务数据】\n{summary}\n\n【年报原文片段】\n{ctx or '（无）'}\n\n【问题】{question}",
    })
    return chat(messages, temperature=0.2, max_tokens=1500)


def stream_answer_question(summary: str, contexts: List[dict], question: str, history: Optional[List[dict]] = None):
    """流式输出回答片段（生成器），用于 SSE 打字机效果。"""
    if not is_configured():
        fallback = answer_question(summary, contexts, question, history)
        # 按小段切分，保持统一流式体验
        step = 24
        for i in range(0, len(fallback), step):
            yield fallback[i:i + step]
        return
    ctx = "\n\n".join(f"[第{c['page']}页] {c['content']}" for c in contexts)
    messages = [{"role": "system", "content": QA_SYSTEM}]
    for h in (history or [])[-6:]:
        if h.get("role") in ("user", "assistant") and h.get("content"):
            messages.append({"role": h["role"], "content": h["content"][:2000]})
    messages.append({
        "role": "user",
        "content": f"【财务数据】\n{summary}\n\n【年报原文片段】\n{ctx or '（无）'}\n\n【问题】{question}",
    })
    with _client().chat.completions.create(
        model=settings.llm_model, messages=messages, temperature=0.2, max_tokens=1500, stream=True
    ) as stream:
        for chunk in stream:
            if not getattr(chunk, "choices", None):
                continue
            delta = getattr(getattr(chunk.choices[0], "delta", None), "content", None)
            if delta:
                yield delta


COMPARE_QA_SYSTEM = (
    "你是一名资深的跨公司及多年度财务对比分析专家。请严格依据提供的【多份财报关键财务数据】和【多份财报原文片段】回答用户问题。"
    "回答要求：1) 对比时必须清晰标明公司名称、年份与来源页码，例如（贵州茅台 2025年第58页）；"
    "2) 优先给出结构化对比结论或 Markdown 表格，避免空泛套话；"
    "3) 资料中未提及的内容请明确说明，不要编造。"
)


def stream_answer_compare_question(
    summaries: List[str],
    contexts: List[dict],
    question: str,
    history: Optional[List[dict]] = None,
):
    """跨多份财报（多年或多家公司）联合流式 RAG 问答。"""
    if not is_configured():
        if not contexts:
            fallback = "当前未配置大语言模型，且未在所选财报中检索到相关原文。"
        else:
            parts = ["当前未配置大语言模型，以下为多份财报中检索到的最相关片段：", ""]
            for c in contexts[:5]:
                tag = f"{c.get('company_name') or ''} {c.get('year') or ''}年 第{c['page']}页".strip()
                parts.append(f"**{tag}**：{c['content'][:220]}…")
                parts.append("")
            fallback = "\n".join(parts)
        for i in range(0, len(fallback), 28):
            yield fallback[i:i + 28]
        return

    summary_block = "\n\n---\n\n".join(summaries)[:6000]
    ctx = "\n\n".join(
        f"[{c.get('company_name') or ''} {c.get('year') or ''}年 第{c['page']}页] {c['content']}"
        for c in contexts
    )
    messages = [{"role": "system", "content": COMPARE_QA_SYSTEM}]
    for h in (history or [])[-6:]:
        if h.get("role") in ("user", "assistant") and h.get("content"):
            messages.append({"role": h["role"], "content": h["content"][:2000]})
    messages.append({
        "role": "user",
        "content": f"【多份财报财务数据】\n{summary_block}\n\n【多份财报原文片段】\n{ctx or '（无）'}\n\n【对比问题】{question}",
    })
    with _client().chat.completions.create(
        model=settings.llm_model, messages=messages, temperature=0.2, max_tokens=1800, stream=True
    ) as stream:
        for chunk in stream:
            if not getattr(chunk, "choices", None):
                continue
            delta = getattr(getattr(chunk.choices[0], "delta", None), "content", None)
            if delta:
                yield delta
