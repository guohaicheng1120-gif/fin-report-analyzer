"""Prometheus 自定义业务可观测性指标（安全降级设计，缺省依赖时自动空操作）。"""
import logging

logger = logging.getLogger(__name__)


class _NoopMetric:
    def labels(self, *args, **kwargs):
        return self

    def inc(self, amount: float = 1.0):
        return None

    def observe(self, value: float):
        return None

    def set(self, value: float):
        return None


try:
    from prometheus_client import Counter, Histogram

    REPORTS_PROCESSED = Counter(
        "finreport_reports_processed_total",
        "Total financial reports processed by status",
        ["status"],
    )
    PDF_PARSE_SECONDS = Histogram(
        "finreport_parse_duration_seconds",
        "Pure PDF text/table parsing duration in seconds",
        buckets=(0.5, 1, 2, 4, 6, 10, 15, 30, 60),
    )
    PIPELINE_TOTAL_SECONDS = Histogram(
        "finreport_total_duration_seconds",
        "End-to-end financial report processing duration including LLM in seconds",
        buckets=(2, 5, 10, 15, 25, 40, 60, 90, 150),
    )
    EXTRACTION_COVERAGE = Histogram(
        "finreport_extraction_coverage_ratio",
        "Core 18 financial statement items extraction coverage ratio (0-1)",
        buckets=(0.2, 0.4, 0.6, 0.75, 0.85, 0.9, 0.95, 1.0),
    )
    LLM_CALLS = Counter(
        "finreport_llm_calls_total",
        "Total LLM calls by task type and outcome",
        ["task", "status"],
    )
    LLM_DURATION = Histogram(
        "finreport_llm_duration_seconds",
        "LLM generation latency in seconds",
        ["task"],
        buckets=(1, 3, 5, 10, 15, 25, 40, 60, 120),
    )
    RAG_QUERIES = Counter(
        "finreport_rag_queries_total",
        "Total RAG queries by retrieval mode",
        ["mode"],
    )
except Exception:  # pragma: no cover
    REPORTS_PROCESSED = _NoopMetric()
    PDF_PARSE_SECONDS = _NoopMetric()
    PIPELINE_TOTAL_SECONDS = _NoopMetric()
    EXTRACTION_COVERAGE = _NoopMetric()
    LLM_CALLS = _NoopMetric()
    LLM_DURATION = _NoopMetric()
    RAG_QUERIES = _NoopMetric()
