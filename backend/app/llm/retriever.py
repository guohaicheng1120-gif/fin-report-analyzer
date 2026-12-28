"""检索模块：财报原文分块 + BM25 与语义向量混合检索（Hybrid RAG + RRF 倒数排名融合）。

架构说明：
1. 第一阶段（BM25 粗召回）：利用 jieba 中文分词 + 金融领域同义词扩展，从全文分块中快速召回 Top-25 候选片段；
2. 第二阶段（语义向量精排 + RRF 融合）：若配置了大模型 API Key 且启用混合检索，调用 OpenAI 兼容 Embeddings 接口
   （如阿里云百炼 text-embedding-v3）计算问题与候选片段的余弦相似度，再通过 RRF（Reciprocal Rank Fusion）
   融合 BM25 排名与语义向量排名；
3. 优雅降级：离线环境、单元测试或 Embedding 接口不可用时，自动无缝回退为纯 BM25 检索，保障系统 100% 稳定。
"""
import hashlib
import logging
import math
import re
import threading
from collections import OrderedDict
from typing import Callable, Dict, List, Optional, Tuple

import jieba
from rank_bm25 import BM25Okapi

from ..config import settings

logger = logging.getLogger(__name__)
jieba.setLogLevel(60)

_STOPWORDS = set("的 了 和 与 及 或 是 在 为 对 等 中 上 下 其 之 以 于 由 被 将 并 也 而 公司 本 年 该 有 无 什么 哪些 怎么 如何 为什么".split())
_TOKEN_RE = re.compile(r"^[\W_]+$")

# 金融领域常见口语化提问 -> 中英文双语年报规范术语同义词扩展，提升跨语言 BM25 粗召回率
_SYNONYMS: Dict[str, List[str]] = {
    "赚钱": ["盈利", "净利润", "毛利率", "营业利润", "roe", "profit", "earnings", "net", "income", "margin"],
    "盈利": ["盈利", "净利润", "毛利率", "营业利润", "profit", "income", "earnings", "gross", "margin"],
    "利润": ["利润", "净利润", "营业利润", "profit", "income", "earnings", "operating"],
    "亏钱": ["亏损", "净利润", "减值", "营业成本", "loss", "impairment", "cost"],
    "营收": ["营业收入", "收入", "销售", "revenue", "revenues", "sales", "net"],
    "收入": ["营业收入", "主营业务收入", "revenue", "revenues", "sales"],
    "毛利率": ["毛利率", "毛利", "营业成本", "gross", "margin", "cost", "sales"],
    "欠债": ["负债", "借款", "偿债", "资产负债率", "流动负债", "debt", "liabilities", "borrowings", "credit"],
    "负债": ["负债", "借款", "债务", "debt", "liabilities", "borrowings", "notes"],
    "还债": ["偿债", "短期借款", "现金流", "流动比率", "liquidity", "debt", "maturities", "credit"],
    "分红": ["分红", "股利", "利润分配", "派发", "现金分红", "dividend", "dividends", "repurchase", "buyback"],
    "回购": ["回购", "股份回购", "repurchase", "buyback", "treasury", "shareholders"],
    "产品": ["主营业务", "产品", "业务", "收入构成", "销量", "products", "services", "segment", "segments", "disaggregation"],
    "业务": ["主营业务", "经营模式", "分部", "business", "segment", "segments", "operations", "services"],
    "客户": ["客户", "前五名客户", "销售额", "集中度", "customer", "customers", "concentration"],
    "供应商": ["供应商", "前五名供应商", "采购额", "原材料", "supplier", "suppliers", "manufacturing", "supply"],
    "关联": ["关联交易", "关联方", "控股股东", "采购", "销售", "related", "party", "parties", "affiliate", "affiliates"],
    "研发": ["研发", "研发费用", "研发投入", "专利", "技术创新", "research", "development", "technology", "innovation"],
    "现金": ["现金流", "货币资金", "经营活动现金流量净额", "回款", "cash", "flows", "operating", "liquidity", "equivalents"],
    "风险": ["风险", "不确定性", "减值", "诉讼", "担保", "risk", "risks", "factors", "uncertainty", "litigation", "competition"],
    "增长": ["增长", "同比", "变动", "扩张", "产能", "growth", "increase", "increased", "demand", "expansion"],
    "人工智能": ["人工智能", "算力", "大模型", "ai", "artificial", "intelligence", "gpu", "cloud", "data", "center"],
    "ai": ["人工智能", "算力", "ai", "artificial", "intelligence", "gpu", "cloud", "model"],
    "revenue": ["营业收入", "收入", "sales", "revenues"],
    "profit": ["净利润", "盈利", "income", "earnings"],
    "risk": ["风险", "风险因素", "uncertainty", "factors"],
    "cash": ["现金流", "货币资金", "operating", "liquidity"],
    "dividend": ["分红", "股利", "利润分配", "repurchase"],
}


def tokenize(text: str, expand_synonyms: bool = False) -> List[str]:
    tokens = [
        w.lower()
        for w in jieba.lcut(text or "")
        if w.strip() and w.lower() not in _STOPWORDS and not _TOKEN_RE.match(w)
    ]
    if expand_synonyms and tokens:
        extra: List[str] = []
        seen = set(tokens)
        for t in tokens:
            for k, vals in _SYNONYMS.items():
                # 英文/ASCII 同义词仅精确匹配（避免 "ai" 误命中 detail/main/retail/taiwan 等英文单词）
                matched = (t == k) or (not k.isascii() and len(k) >= 2 and k in t)
                if matched:
                    for v in vals:
                        vl = v.lower()
                        if vl not in seen:
                            extra.append(vl)
                            seen.add(vl)
        if extra:
            tokens = tokens + extra
    return tokens


def chunk_pages(pages: List[str], size: int = 500, overlap: int = 80) -> List[Tuple[int, str]]:
    """按页切分为约 size 字的片段，返回 [(页码(从1开始), 文本)]。"""
    step = max(1, size - overlap)
    chunks: List[Tuple[int, str]] = []
    for page_no, text in enumerate(pages, start=1):
        text = (text or "").strip()
        if len(text) < 30:
            continue
        start = 0
        while start < len(text):
            piece = text[start:start + size]
            if len(piece.strip()) >= 30:
                chunks.append((page_no, piece))
            if start + size >= len(text):
                break
            start += step
    return chunks


# ---------------------------------------------------------------------------
# 语义向量（Embedding）缓存与批量调用（适配百炼单次最多 10 条限制）
# ---------------------------------------------------------------------------
_EMBED_CACHE: "OrderedDict[str, List[float]]" = OrderedDict()
_EMBED_LOCK = threading.Lock()
_EMBED_CACHE_MAX = 600
_EMBED_BATCH_SIZE = 10
_EMBED_CLIENT = None
_EMBED_CLIENT_SIG = None


def _get_embed_client():
    global _EMBED_CLIENT, _EMBED_CLIENT_SIG
    sig = (settings.llm_api_key, settings.llm_base_url)
    with _EMBED_LOCK:
        if _EMBED_CLIENT is None or _EMBED_CLIENT_SIG != sig:
            from openai import OpenAI

            _EMBED_CLIENT = OpenAI(api_key=settings.llm_api_key, base_url=settings.llm_base_url, timeout=15)
            _EMBED_CLIENT_SIG = sig
        return _EMBED_CLIENT


def _embed_key(text: str) -> str:
    raw = f"{settings.llm_base_url}|{settings.embedding_model}:{(text or '')[:800]}".encode("utf-8", errors="ignore")
    return hashlib.sha1(raw).hexdigest()


def _cosine(a: List[float], b: List[float]) -> float:
    if len(a) != len(b) or not a:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def embed_texts(texts: List[str]) -> Optional[List[List[float]]]:
    """批量获取文本向量（带进程内 LRU 缓存），失败时返回 None 以自动降级到 BM25。"""
    if not texts or not settings.llm_api_key or not settings.enable_hybrid_rag or not settings.embedding_model:
        return None

    keys = [_embed_key(t) for t in texts]
    vectors: List[Optional[List[float]]] = [None] * len(texts)
    missing_indices: List[int] = []

    with _EMBED_LOCK:
        for i, k in enumerate(keys):
            vec = _EMBED_CACHE.get(k)
            if vec is not None:
                _EMBED_CACHE.move_to_end(k)
                vectors[i] = vec
            else:
                missing_indices.append(i)

    if missing_indices:
        try:
            client = _get_embed_client()
            for start in range(0, len(missing_indices), _EMBED_BATCH_SIZE):
                batch_idx = missing_indices[start:start + _EMBED_BATCH_SIZE]
                batch_inputs = [((texts[i] or "")[:800].strip() or "_") for i in batch_idx]
                resp = client.embeddings.create(model=settings.embedding_model, input=batch_inputs)
                if not resp.data or len(resp.data) != len(batch_idx):
                    return None
                ordered_data = sorted(enumerate(resp.data), key=lambda pair: getattr(pair[1], "index", pair[0]))
                with _EMBED_LOCK:
                    for idx, (_, item) in zip(batch_idx, ordered_data):
                        vec = list(item.embedding)
                        vectors[idx] = vec
                        _EMBED_CACHE[keys[idx]] = vec
                        while len(_EMBED_CACHE) > _EMBED_CACHE_MAX:
                            _EMBED_CACHE.popitem(last=False)
        except Exception as e:
            logger.warning("Embedding 向量检索不可用，自动降级为 BM25：%s", e)
            return None

    if any(v is None for v in vectors):
        return None
    return vectors  # type: ignore[return-value]


def current_rag_mode() -> str:
    if settings.llm_api_key and settings.enable_hybrid_rag and settings.embedding_model:
        return f"Hybrid RAG (BM25 + {settings.embedding_model})"
    return "BM25 关键词检索"


class Retriever:
    def __init__(self, chunks: List[Tuple[int, str]]):
        self.chunks = chunks
        self._corpus = [tokenize(c[1]) or ["_"] for c in chunks]
        self._corpus_sets = [set(toks) for toks in self._corpus]
        self.bm25 = BM25Okapi(self._corpus) if self._corpus else None

    def search(self, query: str, k: int = 5, use_hybrid: bool = True) -> List[dict]:
        if not self.bm25:
            return []
        q = tokenize(query, expand_synonyms=True)
        if not q:
            return []
        scores = self.bm25.get_scores(q)
        cand_limit = min(len(self.chunks), max(k * 4, 20)) if use_hybrid else k
        ranked = [i for i in sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:cand_limit] if scores[i] > 0]
        if not ranked:
            # 极小文档（如 <= 4 块）或高频词导致 BM25 IDF <= 0 时，降级为词项重合度打分，确保不漏检
            q_set = set(q)
            overlap_scores = [len(q_set & cs) for cs in self._corpus_sets]
            ranked = [
                i for i in sorted(range(len(overlap_scores)), key=lambda i: overlap_scores[i], reverse=True)[:cand_limit]
                if overlap_scores[i] > 0
            ]
            if not ranked:
                return []
            scores = [float(x) for x in overlap_scores]

        # Hybrid RAG：对 BM25 粗召回候选做语义向量精排 + RRF 融合
        if use_hybrid and len(ranked) > 1 and settings.enable_hybrid_rag and settings.llm_api_key:
            cand_texts = [self.chunks[i][1] for i in ranked]
            vecs = embed_texts([query] + cand_texts)
            if vecs and len(vecs) == len(cand_texts) + 1:
                q_vec = vecs[0]
                sim_list = [_cosine(q_vec, v) for v in vecs[1:]]
                vec_order = sorted(range(len(ranked)), key=lambda pos: sim_list[pos], reverse=True)
                vec_rank = {pos: r + 1 for r, pos in enumerate(vec_order)}

                fused = []
                rrf_k = 60.0
                for bm25_pos, chunk_idx in enumerate(ranked):
                    rrf = 1.0 / (rrf_k + bm25_pos + 1) + 1.0 / (rrf_k + vec_rank[bm25_pos])
                    fused.append((rrf, chunk_idx, float(scores[chunk_idx]), float(sim_list[bm25_pos])))
                fused.sort(key=lambda x: x[0], reverse=True)
                return [
                    {
                        "page": self.chunks[idx][0],
                        "content": self.chunks[idx][1],
                        "score": round(rrf * 100, 3),
                        "bm25_score": round(b_sc, 3),
                        "vector_score": round(v_sc, 3),
                        "retrieval_mode": "hybrid_rrf",
                    }
                    for rrf, idx, b_sc, v_sc in fused[:k]
                ]

        return [
            {
                "page": self.chunks[i][0],
                "content": self.chunks[i][1],
                "score": round(float(scores[i]), 3),
                "retrieval_mode": "bm25",
            }
            for i in ranked[:k]
        ]


# 进程内 LRU 缓存（含版本签名与失效代数，防止 Celery 重跑或多进程脑裂命中脏缓存）
_cache: "OrderedDict[int, Tuple[str, Retriever]]" = OrderedDict()
_gen: Dict[int, int] = {}
_lock = threading.Lock()
_CACHE_SIZE = 8


def get_retriever(
    report_id: int,
    loader: Callable[[], List[Tuple[int, str]]],
    version: str = "",
) -> Retriever:
    with _lock:
        start_gen = _gen.get(report_id, 0)
        entry = _cache.get(report_id)
        if entry is not None and (not version or entry[0] == version):
            _cache.move_to_end(report_id)
            return entry[1]
    retriever_obj = Retriever(loader())
    with _lock:
        if _gen.get(report_id, 0) == start_gen:
            _cache[report_id] = (version, retriever_obj)
            while len(_cache) > _CACHE_SIZE:
                _cache.popitem(last=False)
    return retriever_obj


def invalidate(report_id: int) -> None:
    with _lock:
        _gen[report_id] = _gen.get(report_id, 0) + 1
        _cache.pop(report_id, None)


def search_multi_reports(
    report_entries: List[dict],
    query: str,
    k_per_report: int = 3,
    k_total: int = 8,
) -> List[dict]:
    """跨多份财报联合检索：保证每份选中财报至少贡献 Top 片段并附带公司/年份/页码元数据。"""
    per_report_hits: List[List[dict]] = []
    for entry in report_entries:
        ret = get_retriever(entry["report_id"], entry["loader"], version=entry.get("version", ""))
        hits = ret.search(query, k=k_per_report, use_hybrid=True)
        enriched = []
        for h in hits:
            item = dict(h)
            item["report_id"] = entry["report_id"]
            item["company_name"] = entry.get("company_name") or ""
            item["year"] = entry.get("year")
            enriched.append(item)
        if enriched:
            per_report_hits.append(enriched)

    # 轮询均衡归并（Round-Robin），避免某一份大年报独占全部上下文
    merged: List[dict] = []
    depth = 0
    while len(merged) < k_total:
        added = False
        for bucket in per_report_hits:
            if depth < len(bucket):
                merged.append(bucket[depth])
                added = True
                if len(merged) >= k_total:
                    break
        if not added:
            break
        depth += 1
    return merged
