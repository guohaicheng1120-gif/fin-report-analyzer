"""公司业务画像与关联交易方提取模块。

从财报原文分块中检索：
1. 主营业务、商业模式、核心竞争力
2. 销售的主要货物 / 产品 / 服务及营收占比
3. 上下游客户与供应商集中度
4. 关联方及关联交易明细（控股股东、母公司、联营/合营企业、关联采购与销售交易方）

配置大模型时输出严格结构化 JSON（带页码引用）；未配置大模型或调用异常时自动降级为正则 + 关键词摘录，保证可用。
"""
import json
import logging
import re
from typing import Dict, List, Optional, Tuple

from ..llm import retriever, service as llm

logger = logging.getLogger(__name__)

_BUSINESS_QUERIES = [
    ("business", "主营业务 主要业务 经营模式 行业情况 核心竞争力", 4),
    ("products", "主要产品 分产品 分行业 营业收入 构成 销售 货物 服务", 5),
    ("cust_supp", "前五名客户 销售额 占年度销售总额 前五名供应商 采购额 关联方销售额", 4),
    ("related", "关联方 关联交易 控股股东 实际控制人 采购商品 接受劳务 出售商品 提供劳务", 6),
]
_BUSINESS_QUERIES_EN = [
    ("business", "business overview company strategy competitive strengths segments", 4),
    ("products", "products services net sales revenue by category disaggregation", 5),
    ("cust_supp", "customers concentration suppliers manufacturing supply chain", 4),
    ("related", "related party transactions affiliates joint ventures agreements", 5),
]

_PROFILE_PROMPT = """你是一名资深股票研究员，请严格根据以下上市公司年报原文摘录，提取该公司的业务画像、主营产品（卖什么货物/服务）、上下游客户供应商情况以及主要关联交易方。

公司：{company}（{code}），报告期：{year}年

【年报原文摘录】
{excerpts}

请只输出一个合法 JSON 对象（不要输出 Markdown 代码块标记或多余解释），字段结构如下：
{{
  "summary": "用 1~2 句通俗的话说明这家公司主要做什么业务、靠什么赚钱",
  "business_model": "详细说明主营业务与经营模式（引用原文页码，如：第10页）",
  "industry_position": "行业地位与核心竞争优势（引用原文页码，未提及则写“年报摘录未明确提及”）",
  "products": [
    {{
      "name": "具体产品/货物/服务名称",
      "category": "产品类别（如：核心产品/衍生服务）",
      "revenue_share": "营收金额或占比（如：1,459亿元 / 占比85.4%，未提及写“未披露”）",
      "description": "该货物或服务的用途、客户群体或特点",
      "page": 12
    }}
  ],
  "customers_suppliers": {{
    "top5_customers_ratio": "前五名客户销售占比（如：12.35%，未提及写“未披露”）",
    "top5_suppliers_ratio": "前五名供应商采购占比（如：20.10%，未提及写“未披露”）",
    "summary": "客户与供应商集中度、主要客户类型及是否涉及关联方说明（注明页码）"
  }},
  "related_parties": [
    {{
      "name": "关联交易方全称或简称",
      "relationship": "与本公司关系（如：控股股东/母公司/同一最终控制方/联营企业/合营企业）",
      "transaction_type": "关联交易内容（如：采购原材料/销售商品/接受劳务/金融存款服务/房屋租赁）",
      "amount": "本期交易金额（如：12.50亿元 或 5,200万元，未提及写“未披露”）",
      "page": 120
    }}
  ]
}}

要求：
1. 严格忠实于给定原文，禁止编造不存在的产品、金额或关联方名称；
2. products 尽量列出 2~8 项主要销售的货物/产品/服务；
3. related_parties 尽量列出最重要的 3~10 家关联方及交易内容；如摘录中确实未出现关联交易方，返回空数组 []；
4. page 填写对应摘录的页码整数（如无法确定填 null）。"""


_CUST_RATIO_RE = re.compile(r"前五名客户销售额[^。；\n]{0,60}?占年度销售总额\s*([\d\.]+%?)")
_SUPP_RATIO_RE = re.compile(r"前五名供应商采购额[^。；\n]{0,60}?占年度采购总额\s*([\d\.]+%?)")


def _gather_excerpts(chunks: List[Tuple[int, str]], max_chars: int = 4200) -> Dict[str, List[dict]]:
    r = retriever.Retriever(chunks)
    sample = "".join(c for _, c in chunks[:8])
    is_en = (sum(1 for ch in sample if "a" <= ch.lower() <= "z") / max(len(sample), 1)) > 0.45
    queries = _BUSINESS_QUERIES_EN if is_en else _BUSINESS_QUERIES
    grouped: Dict[str, List[dict]] = {}
    seen = set()
    total = 0
    for tag, q, k in queries:
        hits = []
        # 内部固定关键词检索直接走极速 BM25（~5ms），避免触发 20 次冗余 Embedding 调用
        for h in r.search(q, k=k, use_hybrid=False):
            key = (h["page"], h["content"][:40])
            if key in seen:
                continue
            seen.add(key)
            hits.append(h)
            total += len(h["content"])
            if total >= max_chars:
                break
        grouped[tag] = hits
        if total >= max_chars:
            break
    return grouped


def _fallback_profile(meta: dict, grouped: Dict[str, List[dict]]) -> dict:
    all_text = "\n".join(h["content"] for hs in grouped.values() for h in hs)
    m_cust = _CUST_RATIO_RE.search(all_text)
    m_supp = _SUPP_RATIO_RE.search(all_text)
    biz_hits = grouped.get("business") or grouped.get("products") or []
    rel_hits = grouped.get("related") or []
    cust_hits = grouped.get("cust_supp") or []

    def _preview(hits: List[dict], n: int = 2) -> str:
        if not hits:
            return "未在原文中检索到相关段落。"
        return "；".join(f"（第{h['page']}页）{h['content'][:180]}…" for h in hits[:n])

    return {
        "mode": "rule",
        "summary": f"{meta.get('company_name') or '该公司'}业务画像（规则摘录模式，配置大模型后可自动提炼结构化产品与关联方清单）。",
        "business_model": _preview(biz_hits, 2),
        "industry_position": _preview(grouped.get("products") or [], 1),
        "products": [
            {
                "name": f"原文产品/营收摘录（第{h['page']}页）",
                "category": "原文摘录",
                "revenue_share": "见摘录",
                "description": h["content"][:220] + "…",
                "page": h["page"],
            }
            for h in (grouped.get("products") or [])[:3]
        ],
        "customers_suppliers": {
            "top5_customers_ratio": (m_cust.group(1).rstrip("%") + "%") if m_cust else "未披露",
            "top5_suppliers_ratio": (m_supp.group(1).rstrip("%") + "%") if m_supp else "未披露",
            "summary": _preview(cust_hits, 1),
        },
        "related_parties": [
            {
                "name": f"关联方原文摘录（第{h['page']}页）",
                "relationship": "详见原文",
                "transaction_type": h["content"][:160] + "…",
                "amount": "见原文",
                "page": h["page"],
            }
            for h in rel_hits[:4]
        ],
        "source_pages": sorted({h["page"] for hs in grouped.values() for h in hs}),
    }


def extract_business_profile(meta: dict, chunks: List[Tuple[int, str]]) -> dict:
    """提取公司主营业务、销售货物/产品、客户供应商及关联交易方画像。"""
    if not chunks:
        return {
            "mode": "empty",
            "summary": "该财报暂无可用原文分块，无法提取业务与关联方画像。",
            "business_model": "",
            "industry_position": "",
            "products": [],
            "customers_suppliers": {"top5_customers_ratio": "未披露", "top5_suppliers_ratio": "未披露", "summary": ""},
            "related_parties": [],
            "source_pages": [],
        }

    grouped = _gather_excerpts(chunks)
    source_pages = sorted({h["page"] for hs in grouped.values() for h in hs})
    if not llm.is_configured():
        return _fallback_profile(meta, grouped)

    section_titles = {
        "business": "一、主营业务与经营模式摘录",
        "products": "二、主要产品/货物与营收构成摘录",
        "cust_supp": "三、主要客户与供应商摘录",
        "related": "四、关联方及关联交易摘录",
    }
    blocks = []
    for tag, title in section_titles.items():
        hits = grouped.get(tag) or []
        if not hits:
            continue
        blocks.append(f"### {title}\n" + "\n\n".join(f"[第{h['page']}页] {h['content']}" for h in hits))
    excerpt_text = "\n\n".join(blocks)[:4200]

    prompt = _PROFILE_PROMPT.format(
        company=meta.get("company_name") or "未知公司",
        code=meta.get("stock_code") or "—",
        year=meta.get("year") or "—",
        excerpts=excerpt_text or "（无）",
    )
    try:
        raw = llm.chat(
            [
                {"role": "system", "content": "你是严谨的上市公司财报信息抽取助手，只输出标准 JSON，不编造事实。"},
                {"role": "user", "content": prompt},
            ],
            temperature=0.1,
            max_tokens=1150,
        )
        m = re.search(r"\{.*\}", raw, re.S)
        if not m:
            raise ValueError("大模型未返回 JSON")
        data = json.loads(m.group(0))
        return {
            "mode": "llm",
            "summary": str(data.get("summary") or "").strip(),
            "business_model": str(data.get("business_model") or "").strip(),
            "industry_position": str(data.get("industry_position") or "").strip(),
            "products": data.get("products") if isinstance(data.get("products"), list) else [],
            "customers_suppliers": data.get("customers_suppliers")
            if isinstance(data.get("customers_suppliers"), dict)
            else {"top5_customers_ratio": "未披露", "top5_suppliers_ratio": "未披露", "summary": ""},
            "related_parties": data.get("related_parties") if isinstance(data.get("related_parties"), list) else [],
            "source_pages": source_pages,
        }
    except Exception as e:
        logger.warning("LLM 业务画像提取失败，降级为规则摘录：%s", e)
        fb = _fallback_profile(meta, grouped)
        fb["llm_error"] = str(e)
        return fb
