"""大语言模型服务：智能分析报告生成、缺失科目补充提取、财报问答。

使用 OpenAI 兼容接口，DeepSeek / 通义千问(DashScope 兼容模式) / Kimi 等只需修改 base_url 与 model。
未配置 API Key 时自动降级为基于规则的模板报告，保证系统可用。
"""
import json
import logging
import re
from typing import Dict, List, Optional

from ..config import settings
from ..parser.items import ITEM_BY_KEY

logger = logging.getLogger(__name__)


def is_configured() -> bool:
    return bool(settings.llm_api_key)


def _client(timeout: Optional[int] = None):
    from openai import OpenAI

    return OpenAI(
        api_key=settings.llm_api_key,
        base_url=settings.llm_base_url,
        timeout=timeout or min(settings.llm_timeout, 60),
        max_retries=1,
    )


def chat(messages: List[dict], temperature: float = 0.3, max_tokens: int = 2500) -> str:
    resp = _client().chat.completions.create(
        model=settings.llm_model, messages=messages, temperature=temperature, max_tokens=max_tokens
    )
    return (resp.choices[0].message.content or "").strip()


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
    u_yi, u_wan, u_base = _CUR_UNIT.get((currency or "CNY").upper(), ("亿元", "万元", "元"))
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
}

ANALYSIS_SYSTEM = PERSPECTIVES["investor"]["system"]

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
    return [
        {"role": "system", "content": p["system"]},
        {
            "role": "user",
            "content": ANALYSIS_PROMPT.format(
                perspective_label=p["label"],
                perspective_focus=p["focus"],
                summary=summary,
                excerpts=excerpt_text or "（无）",
            ),
        },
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
            meta, indicators, risks, note="（当前未配置大语言模型 API Key，以下为规则引擎自动生成的报告。）"
        )
        for i in range(0, len(fallback), 32):
            yield fallback[i:i + 32]
        return
    messages = _build_analysis_messages(meta, financials, indicators, risks, excerpts, perspective=perspective)
    stream = _client().chat.completions.create(
        model=settings.llm_model, messages=messages, temperature=0.3, max_tokens=1800, stream=True
    )
    for chunk in stream:
        delta = chunk.choices[0].delta.content if chunk.choices else None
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

    # 1. 校验页码引用（如 第58页 / P58）
    cited_pages = [int(m) for m in re.findall(r"第\s*(\d{1,4})\s*页", text)]
    unique_pages = sorted(set(cited_pages))
    invalid_pages = [p for p in unique_pages if p < 1 or (page_count and p > page_count)]
    valid_pages = [p for p in unique_pages if p not in invalid_pages]

    # 2. 校验核心财务金额（兼容亿元/亿美元/亿港元/亿欧元/亿新台币/亿日元/亿英镑/亿丹麦克朗）与百分比指标
    fin_items = financials or {}
    ind_map = {x.get("key"): x.get("value") for x in (indicators or []) if isinstance(x, dict)}
    u_yi = _CUR_UNIT.get((currency or "CNY").upper(), ("亿元", "万元", "元"))[0]
    yi_pat = r"([-+]?\d[\d,]*(?:\.\d+)?)\s*(?:亿元|亿美元|亿港元|亿欧元|亿新台币|亿日元|亿英镑|亿丹麦克朗|亿)"

    checks_spec = [
        ("营业收入", (fin_items.get("revenue") or {}).get("current") or (fin_items.get("total_revenue") or {}).get("current"), "yi", rf"营业收入[^。；;\n]{{0,26}}?{yi_pat}"),
        ("净利润", (fin_items.get("net_profit") or {}).get("current"), "yi", rf"(?<!归母)净利润[^。；;\n]{{0,26}}?{yi_pat}"),
        ("归母净利润", (fin_items.get("parent_net_profit") or {}).get("current"), "yi", rf"归母净利润[^。；;\n]{{0,26}}?{yi_pat}"),
        ("经营现金流", (fin_items.get("operating_cash_flow") or {}).get("current"), "yi", rf"经营(?:活动)?现金流(?:量净额)?[^。；;\n]{{0,26}}?{yi_pat}"),
        ("ROE", ind_map.get("roe"), "pct", r"(?:ROE|净资产收益率)[^。；;\n]{0,22}?([-+]?\d+(?:\.\d+)?)\s*%"),
        ("毛利率", ind_map.get("gross_margin"), "pct", r"毛利率[^。；;\n]{0,22}?([-+]?\d+(?:\.\d+)?)\s*%"),
        ("资产负债率", ind_map.get("debt_ratio"), "pct", r"资产负债率[^。；;\n]{0,22}?([-+]?\d+(?:\.\d+)?)\s*%"),
    ]

    details = []
    checked_metrics = 0
    matched_metrics = 0
    for label, truth, kind, pattern in checks_spec:
        if truth is None:
            continue
        m = re.search(pattern, text)
        if not m:
            continue
        cited_val = float(m.group(1).replace(",", ""))
        expected = round(truth / 1e8, 2) if kind == "yi" else round(float(truth), 2)
        unit = u_yi if kind == "yi" else "%"
        tol = max(abs(expected) * 0.05, 0.5 if kind == "yi" else 0.8)
        ok = abs(cited_val - expected) <= tol
        checked_metrics += 1
        if ok:
            matched_metrics += 1
        details.append({
            "metric": label,
            "cited": f"{cited_val:.2f}{unit}",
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


def template_analysis(meta: dict, indicators: List[dict], risks: List[dict], note: str = "") -> str:
    by_cat: Dict[str, List[dict]] = {}
    for row in indicators:
        by_cat.setdefault(row["category_name"], []).append(row)
    name = meta.get("company_name") or "该公司"
    out = [f"# {name} {meta.get('year') or ''} 年度财务分析报告", ""]
    if note:
        out += [f"> {note}", ""]
    out += ["## 一、财务指标概览", ""]
    for cat, rows in by_cat.items():
        out.append(f"**{cat}**：")
        for r in rows:
            if r["value"] is not None:
                out.append(f"- {r['name']}：{fmt_indicator(r['value'], r['unit'])}（上期 {fmt_indicator(r.get('previous'), r['unit'])}）")
        out.append("")
    out += ["## 二、风险提示", ""]
    if risks:
        level_name = {"high": "高", "medium": "中", "low": "低"}
        for r in risks:
            out.append(f"- **[{level_name[r['level']]}风险] {r['title']}**：{r['detail']}")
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
        prompt = EXTRACT_PROMPT.format(
            statement=STATEMENT_NAMES[statement], text=text[:8000],
            items="、".join(ITEM_BY_KEY[k].name for k in keys), mapping=mapping,
        )
        try:
            content = chat([{"role": "user", "content": prompt}], temperature=0, max_tokens=1000)
            m = re.search(r"\{.*\}", content, re.S)
            if m:
                data = json.loads(m.group(0))
                result.update({k: v for k, v in data.items() if k in keys and v})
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
    stream = _client().chat.completions.create(
        model=settings.llm_model, messages=messages, temperature=0.2, max_tokens=1500, stream=True
    )
    for chunk in stream:
        delta = chunk.choices[0].delta.content if chunk.choices else None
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
    stream = _client().chat.completions.create(
        model=settings.llm_model, messages=messages, temperature=0.2, max_tokens=1800, stream=True
    )
    for chunk in stream:
        delta = chunk.choices[0].delta.content if chunk.choices else None
        if delta:
            yield delta
