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


def _client():
    from openai import OpenAI

    return OpenAI(api_key=settings.llm_api_key, base_url=settings.llm_base_url, timeout=settings.llm_timeout)


def chat(messages: List[dict], temperature: float = 0.3, max_tokens: int = 2500) -> str:
    resp = _client().chat.completions.create(
        model=settings.llm_model, messages=messages, temperature=temperature, max_tokens=max_tokens
    )
    return (resp.choices[0].message.content or "").strip()


# ---------------------------------------------------------------------------
# 数据格式化
# ---------------------------------------------------------------------------
def fmt_amount(v: Optional[float]) -> str:
    if v is None:
        return "—"
    if abs(v) >= 1e8:
        return f"{v / 1e8:.2f}亿元"
    if abs(v) >= 1e4:
        return f"{v / 1e4:.2f}万元"
    return f"{v:.2f}元"


def fmt_indicator(v: Optional[float], unit: str) -> str:
    if v is None:
        return "—"
    return f"{v:.2f}{unit}"


def build_data_summary(meta: dict, financials: Dict[str, dict], indicators: List[dict], risks: List[dict]) -> str:
    lines = [f"公司：{meta.get('company_name') or '未知'}（{meta.get('stock_code') or '—'}），报告期：{meta.get('year') or '—'}年度"]
    lines.append("\n【主要财务数据】（本期 / 上期）")
    for key, v in financials.items():
        if v.get("current") is None:
            continue
        pg = f"（第{v['page']}页）" if v.get("page") else ""
        lines.append(f"- {v['name']}{pg}：{fmt_amount(v['current'])} / {fmt_amount(v.get('previous'))}")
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
# 智能分析报告
# ---------------------------------------------------------------------------
ANALYSIS_SYSTEM = (
    "你是一名资深的证券分析师和注册会计师，擅长解读上市公司年度报告。"
    "请严格依据用户提供的财务数据和原文摘录进行分析，不得编造数据；数据缺失时请明确说明。"
    "语言专业但通俗易懂，面向普通投资者。"
)

ANALYSIS_PROMPT = """请根据以下资料，撰写一份该公司年度财务分析报告。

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
3. 引用数字时保留两位小数，金额使用“亿元”。
4. 总字数控制在 800~1200 字，语言精炼、重点突出。
5. 本报告仅供学习研究，不构成投资建议，请在末尾注明。"""


def generate_analysis(meta: dict, financials: Dict[str, dict], indicators: List[dict], risks: List[dict],
                      excerpts: List[dict]) -> str:
    summary = build_data_summary(meta, financials, indicators, risks)
    if not is_configured():
        return template_analysis(meta, indicators, risks, note="（当前未配置大语言模型 API Key，以下为规则引擎自动生成的报告。）")
    excerpt_text = "\n\n".join(f"[第{e['page']}页] {e['content']}" for e in excerpts)[:4000]
    messages = [
        {"role": "system", "content": ANALYSIS_SYSTEM},
        {"role": "user", "content": ANALYSIS_PROMPT.format(summary=summary, excerpts=excerpt_text or "（无）")},
    ]
    return chat(messages, temperature=0.3, max_tokens=1800)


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
