"""检索模块：财报原文分块 + BM25 关键词检索（jieba 中文分词）。

选择 BM25 而非向量检索的原因：无需额外的 Embedding 服务和向量数据库，部署简单、成本低，
对财报这类术语明确的文本检索效果良好。
"""
import re
import threading
from collections import OrderedDict
from typing import List, Tuple

import jieba
from rank_bm25 import BM25Okapi

jieba.setLogLevel(60)

_STOPWORDS = set("的 了 和 与 及 或 是 在 为 对 等 中 上 下 其 之 以 于 由 被 将 并 也 而 公司 本 年 该 有 无".split())
_TOKEN_RE = re.compile(r"^[\W_]+$")


def tokenize(text: str) -> List[str]:
    return [w for w in jieba.lcut(text) if w.strip() and w not in _STOPWORDS and not _TOKEN_RE.match(w)]


def chunk_pages(pages: List[str], size: int = 500, overlap: int = 80) -> List[Tuple[int, str]]:
    """按页切分为约 size 字的片段，返回 [(页码(从1开始), 文本)]。"""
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
            start += size - overlap
    return chunks


class Retriever:
    def __init__(self, chunks: List[Tuple[int, str]]):
        self.chunks = chunks
        corpus = [tokenize(c[1]) or ["_"] for c in chunks]
        self.bm25 = BM25Okapi(corpus) if corpus else None

    def search(self, query: str, k: int = 5) -> List[dict]:
        if not self.bm25:
            return []
        q = tokenize(query)
        if not q:
            return []
        scores = self.bm25.get_scores(q)
        ranked = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:k]
        return [
            {"page": self.chunks[i][0], "content": self.chunks[i][1], "score": round(float(scores[i]), 3)}
            for i in ranked
            if scores[i] > 0
        ]


# 进程内 LRU 缓存，避免每次问答都重新建立索引
_cache: "OrderedDict[int, Retriever]" = OrderedDict()
_lock = threading.Lock()
_CACHE_SIZE = 8


def get_retriever(report_id: int, loader) -> Retriever:
    with _lock:
        if report_id in _cache:
            _cache.move_to_end(report_id)
            return _cache[report_id]
    retriever = Retriever(loader())
    with _lock:
        _cache[report_id] = retriever
        while len(_cache) > _CACHE_SIZE:
            _cache.popitem(last=False)
    return retriever


def invalidate(report_id: int) -> None:
    with _lock:
        _cache.pop(report_id, None)
