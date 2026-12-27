"""全系统深度排查修复的回归测试套件。"""

import io
import math
import uuid

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.analysis.business_profile import _gather_excerpts
from app.analysis.indicators import compute_dupont, compute_indicators, compute_scores
from app.analysis.risk import detect_risks
from app.analysis.sustainability import evaluate_sustainability
from app.analysis.valuation import compute_valuation
from app.database import SessionLocal
from app.llm.retriever import chunk_pages, tokenize
from app.llm.service import verify_analysis_citations
from app.main import app
from app.models import Report, User
from app.parser.financial_extractor import (
    _pick_period_amounts,
    extract_from_lines,
    extract_from_tables,
    match_label,
)
from app.parser.utils import clean_text, parse_number
from app.services.excel_export import _safe_text, build_report_xlsx
from app.services.html_export import build_report_html_brief
from app.services.pipeline import regenerate_analysis
from app.services.sec_edgar import is_valid_sec_url, validate_cik
from app.storage import LocalStorage


# ---------------------------------------------------------------------------
# 1. 解析器 & 数值安全回归测试
# ---------------------------------------------------------------------------


def test_parse_number_double_negative_and_non_finite():
    assert parse_number("(-1,234.56)") == -1234.56
    assert parse_number("(1,234.56)") == -1234.56
    assert parse_number("（-98.5）") == -98.5
    assert parse_number("NaN") is None
    assert parse_number("inf") is None
    assert parse_number("-Infinity") is None
    assert parse_number(True) is None
    assert parse_number(False) is None
    assert parse_number(float("nan")) is None
    assert parse_number(float("inf")) is None


def test_clean_text_strips_xml_control_chars():
    s = "营收\x00\x0c100亿元\x0b\n净利润20亿元"
    cleaned = clean_text(s)
    assert "\x00" not in cleaned
    assert "\x0c" not in cleaned
    assert "\x0b" not in cleaned
    assert "营收" in cleaned and "净利润20亿元" in cleaned


def test_pick_period_amounts_handles_footnote_and_dash():
    # 附注编号 "7.1" + 本期 + 上期 -> 忽略附注编号 7.1
    cur, prev = _pick_period_amounts([7.1, 150000000.0, 120000000.0])
    assert cur == 150000000.0 and prev == 120000000.0

    # 附注为 "-" (None) + 本期 + 上期 -> 不能错位把 None 当成 cur
    cur2, prev2 = _pick_period_amounts([None, 50000000.0, 42000000.0])
    assert cur2 == 50000000.0 and prev2 == 42000000.0


def test_match_label_blocks_english_disaggregation_suffix():
    # 英文细分行不应剥离后缀后误匹配为合并总收入
    assert match_label(["Revenue", "from", "Products"], "income") is None
    assert match_label(["Total", "Net", "Sales"], "income") == "revenue"


def test_extract_from_lines_and_tables_stop_at_parent_statement():
    table = [
        ["项目", "附注", "2025年", "2024年"],
        ["资产总计", "七、1", "500,000,000.00", "450,000,000.00"],
        ["母公司资产负债表", "", "", ""],
        ["资产总计", "", "120,000,000.00", "110,000,000.00"],
    ]
    extracted = extract_from_tables([table], "balance")
    assert extracted["total_assets"][0] == 500_000_000.0

    # 文本行同样不会越界提取母公司表，且正确跳过附注 "—"
    lines = [
        "营业收入 — 200,000,000.00 180,000,000.00",
        "归属于母公司所有者的净利润 35,000,000.00 30,000,000.00",
    ]
    got = extract_from_lines(lines, "income")
    assert got["revenue"] == (200_000_000.0, 180_000_000.0)
    assert got["parent_net_profit"] == (35_000_000.0, 30_000_000.0)


# ---------------------------------------------------------------------------
# 2. 财务指标、风险、可持续性与估值数学边界回归测试
# ---------------------------------------------------------------------------


def test_negative_equity_and_negative_profit_do_not_invert_ratios():
    # 资不抵债（净资产为负）且亏损的企业，ROE / 权益乘数 / 净现比必须返回 None，不能负负得正！
    cur = {
        "total_assets": 100.0,
        "total_liabilities": 150.0,
        "total_equity": -50.0,
        "parent_equity": -50.0,
        "revenue": 80.0,
        "operating_cost": 90.0,
        "net_profit": -20.0,
        "parent_net_profit": -20.0,
        "operating_cash_flow": -30.0,
    }
    prev = {
        "total_assets": 120.0,
        "total_liabilities": 140.0,
        "total_equity": -20.0,
        "parent_equity": -20.0,
        "revenue": 90.0,
        "operating_cost": 85.0,
        "net_profit": -10.0,
        "parent_net_profit": -10.0,
        "operating_cash_flow": -15.0,
    }
    ind = compute_indicators(cur, prev)
    dupont = compute_dupont(cur, prev)
    assert ind["roe"] is None
    assert ind["cash_to_profit"] is None
    assert ind["financial_leverage"] is None
    assert dupont["current"]["equity_multiplier"] is None
    assert dupont["current"]["roe"] is None

    # 银行高负债不应把偿债能力一刀切打 0 分
    bank_scores = compute_scores(
        {
            "debt_ratio": 92.0,
            "roe": 12.0,
            "net_margin": 35.0,
            "revenue_growth": 5.0,
            "net_profit_growth": 6.0,
            "cash_to_profit": 1.1,
        },
        is_financial=True,
    )
    assert bank_scores["solvency"] >= 60


def test_risk_detection_handles_bank_total_revenue_and_zero_denominator():
    cur = {
        "total_revenue": 1000.0,
        "total_assets": 5000.0,
        "accounts_receivable": 100.0,
        "inventory": 50.0,
    }
    prev = {
        "total_revenue": 0.0,
        "total_assets": 4800.0,
        "accounts_receivable": 90.0,
        "inventory": 40.0,
    }
    # 不应抛 ZeroDivisionError
    risks = detect_risks(cur, prev, {}, is_financial=False)
    assert isinstance(risks, list)


def test_sustainability_cagr_elapsed_years_and_single_year_cap():
    # 非连续年份 2020 -> 2022 -> 2024：实际跨度应为 4 年而非 2 年
    merged = {
        2020: {"revenue": 100e8, "operating_cost": 60e8, "net_profit": 20e8, "operating_cash_flow": 22e8, "total_equity": 100e8, "parent_equity": 100e8, "parent_net_profit": 20e8},
        2022: {"revenue": 121e8, "operating_cost": 71e8, "net_profit": 24e8, "operating_cash_flow": 25e8, "total_equity": 120e8, "parent_equity": 120e8, "parent_net_profit": 24e8},
        2024: {"revenue": 146.41e8, "operating_cost": 85e8, "net_profit": 30e8, "operating_cash_flow": 33e8, "total_equity": 145e8, "parent_equity": 145e8, "parent_net_profit": 30e8},
    }
    sus = evaluate_sustainability("600519", "测试公司", merged)
    assert sus["cagr_span_years"] == 4
    assert sus["revenue_cagr"] == pytest.approx(10.0, abs=0.1)

    # 仅 1 年样本不能给 "强可持续性"
    sus1 = evaluate_sustainability("600519", "测试公司", {2024: merged[2024]})
    assert sus1["enough_years"] is False
    assert sus1["level"] != "high"


def test_valuation_negative_pe_pb_never_rated_undervalued():
    # 亏损且负净资产公司的手工测算：PE/PB 必须过滤为 None，绝不能判定为 "低估"
    latest_fin = {
        "revenue": 50e8,
        "net_profit": -10e8,
        "parent_net_profit": -10e8,
        "total_equity": -5e8,
        "parent_equity": -5e8,
        "operating_cash_flow": -8e8,
    }
    val = compute_valuation(
        stock_code="000001",
        company_name="亏损测试",
        latest_financials=latest_fin,
        manual_price=10.0,
        manual_total_shares_yi=10.0,
        fetch_market=False,
    )
    assert val["metrics"]["pe_ttm"] is None
    assert val["metrics"]["pb"] is None
    assert val["assessment"]["rating_code"] != "undervalued"


# ---------------------------------------------------------------------------
# 3. 存储路径穿越、SSRF 防护、RAG 分词与引用核验回归测试
# ---------------------------------------------------------------------------


def test_local_storage_blocks_sibling_prefix_traversal(tmp_path):
    base = tmp_path / "uploads"
    sibling = tmp_path / "uploads_evil"
    base.mkdir()
    sibling.mkdir()
    st = LocalStorage(str(base))
    with pytest.raises(ValueError):
        st._path("../uploads_evil/secret.pdf")
    with pytest.raises(ValueError):
        st._path("../../etc/passwd")
    assert st._path("ok_report.pdf").startswith(str(base))


def test_sec_edgar_ssrf_and_cik_validation():
    assert is_valid_sec_url("https://www.sec.gov/Archives/edgar/data/320193/000032019324000123/aapl-20240928.htm")
    assert not is_valid_sec_url("http://169.254.169.254/latest/meta-data/")
    assert not is_valid_sec_url("https://evil.com/Archives/edgar/data/1/a.htm")
    assert not is_valid_sec_url("https://www.sec.gov/Archives/edgar/../../../etc/passwd")
    assert not is_valid_sec_url("javascript:alert(1)")
    assert validate_cik("320193") == "0000320193"
    with pytest.raises(ValueError):
        validate_cik("../admin")


def test_retriever_ai_synonym_does_not_pollute_english_words():
    # "detail" / "retail" / "main" 包含子串 "ai"，绝不能被扩展出 "人工智能" / "大模型"
    toks_detail = tokenize("revenue detail retail main explain", expand_synonyms=True)
    assert "人工智能" not in toks_detail
    assert "大模型" not in toks_detail
    # 独立英文词 "ai" 或中文 "人工智能" 应正常扩展
    assert "人工智能" in tokenize("AI strategy", expand_synonyms=True)
    assert "artificial" in tokenize("人工智能业务", expand_synonyms=True)

    # chunk_pages 防止 overlap >= size 死循环
    chunks = chunk_pages(["abcdef" * 200], size=100, overlap=150)
    assert len(chunks) > 0


def test_business_profile_gather_excerpts_does_not_starve_related_parties():
    # 前面放大量主营业务噪音页，后面放客户供应商与关联交易页，必须全部进入对应分组
    chunks = [(i, "本公司主营业务与主要产品说明：" + ("核心产品详情" * 80)) for i in range(1, 25)]
    chunks.append((30, "前五名客户销售额占年度销售总额比例 38.5%，前五名供应商采购占比 25.1%。"))
    chunks.append((55, "重大关联交易：向控股股东集团采购原材料金额 12.6 亿元，定价公允。"))
    grouped = _gather_excerpts(chunks, max_chars=2400)
    assert len(grouped["cust_supp"]) >= 1
    assert len(grouped["related"]) >= 1


def test_verify_analysis_citations_handles_yoy_and_currency_mismatch():
    fin_items = {
        "revenue": {"current": 1000e8, "previous": 900e8},
        "net_profit": {"current": 250e8, "previous": 200e8},
    }
    ind_items = [{"key": "roe", "value": 28.5}]

    # 正确的美元报告 + 同比句不应误报
    good_md = "报告期实现营业收入由上期 900.00 亿美元增长至 1,000.00 亿美元，净利润 250.00 亿美元，净资产收益率 (ROE) 为 28.50%（参见 P12）。"
    res_good = verify_analysis_citations(good_md, fin_items, ind_items, page_count=120, currency="USD")
    assert res_good["status"] == "verified", res_good
    assert res_good["valid_page_citations"] == 1
    assert res_good["matched_metrics"] == 3

    # 币种写错（把美元写成人民币元）应当检出不一致
    bad_cur_md = "本期营业收入为 1,000.00 亿元，净利润 250.00 亿元（第 12 页）。"
    res_bad = verify_analysis_citations(bad_cur_md, fin_items, ind_items, page_count=120, currency="USD")
    assert res_bad["status"] == "warning", res_bad


# ---------------------------------------------------------------------------
# 4. 导出安全（Excel 公式注入 + 非法 XML 字符 + HTML 富文本）与流水线回归测试
# ---------------------------------------------------------------------------


def test_excel_and_html_export_safe_with_dirty_chars_and_formulas():
    assert _safe_text("=CMD|' /C calc'!A0").startswith("'")
    assert _safe_text("+1+1").startswith("'")
    assert _safe_text("@SUM(A1)").startswith("'")
    assert "\x0c" not in _safe_text("正常文本\x0c附带换页符")

    rep = Report(
        id=9999,
        filename="dirty\x0c.pdf",
        storage_key="dirty.pdf",
        status="done",
        company_name="=EVIL_COMPANY\x0c",
        stock_code="600519",
        year=2025,
        page_count=100,
        financials={
            "currency": "CNY",
            "items": {
                "revenue": {"name": "营业收入", "statement": "income", "current": 100e8, "previous": 80e8, "page": 10},
                "net_profit": {"name": "净利润", "statement": "income", "current": 30e8, "previous": 24e8, "page": 10},
            },
            "checks": [],
        },
        indicators={
            "is_financial_company": False,
            "items": [{"key": "roe", "category": "profitability", "category_name": "盈利能力", "name": "ROE", "value": 25.0, "previous": 22.0, "unit": "%", "formula": "净利润/净资产"}],
            "scores": {"solvency": 80, "profitability": 90, "operation": 75, "growth": 85, "cashflow": 88},
            "dupont": {"current": {"roe": 25.0, "net_margin": 30.0, "asset_turnover": 0.6, "equity_multiplier": 1.39}, "previous": {}},
            "altman_z": {"applicable": True, "score": 4.5, "zone": "安全区", "level": "safe", "components": {}},
        },
        risks=[{"level": "low", "title": "+危险公式风险", "detail": "详情\x0b说明"}],
        analysis="### 总结\n1. 第一点\n2. 第二点\n\n本期营业收入 100.00 亿元（第 10 页）。\n\n| 指标 | 数值 |\n| --- | --- |\n| ROE | 25% |\n",
    )
    xlsx_bytes = build_report_xlsx(rep)
    wb = load_workbook(io.BytesIO(xlsx_bytes))
    assert "概览与风险" in wb.sheetnames
    ws_overview = wb["概览与风险"]
    # 确认公式注入已被前置单引号中和且非法控制符已清理
    all_cells = [str(cell) for row in ws_overview.iter_rows(values_only=True) for cell in row if cell is not None]
    assert any(v.startswith("'+危险公式风险") for v in all_cells)
    assert all("\x0c" not in v and "\x0b" not in v for v in all_cells)

    html = build_report_html_brief(rep).decode("utf-8")
    assert "<table>" in html and "<ol>" in html and "verify-verified" in html
    assert "=EVIL_COMPANY" in html and "\x0c" not in html


def test_regenerate_analysis_no_name_error_and_token_revocation_on_pwd_change():
    with TestClient(app) as client:
        username = f"reg_{uuid.uuid4().hex[:8]}"
        r = client.post("/api/auth/register", json={"username": username, "password": "password123"})
        assert r.status_code == 200
        old_token = r.json()["access_token"]
        old_hdr = {"Authorization": f"Bearer {old_token}"}

        # 修改密码后：旧 token 应立刻失效（401），返回的新 access_token 应可正常使用
        pwd_resp = client.post(
            "/api/auth/password",
            headers=old_hdr,
            json={"old_password": "password123", "new_password": "newpassword456"},
        )
        assert pwd_resp.status_code == 200
        new_token = pwd_resp.json().get("access_token")
        assert new_token and new_token != old_token
        assert client.get("/api/auth/me", headers=old_hdr).status_code == 401
        assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {new_token}"}).status_code == 200

        # 验证 /compare 自动去重 report_ids，重复传同一个 ID 应拒绝 (<2 份)
        dup_cmp = client.get("/api/companies/compare?report_ids=1,1", headers={"Authorization": f"Bearer {new_token}"})
        assert dup_cmp.status_code == 400

        # 验证 regenerate_analysis 不再出现 NameError: name 'result' is not defined
        db = SessionLocal()
        try:
            u = db.query(User).filter(User.username == username).first()
            rep = Report(
                user_id=u.id,
                filename="demo.pdf",
                storage_key="demo_nonexistent.pdf",
                status="done",
                company_name="测试科技",
                stock_code="688001",
                year=2025,
                page_count=50,
                financials={
                    "currency": "USD",
                    "items": {
                        "revenue": {"name": "营业收入", "current": 100e8, "previous": 80e8},
                        "net_profit": {"name": "净利润", "current": 20e8, "previous": 15e8},
                    },
                },
                indicators={"items": [{"key": "roe", "name": "ROE", "value": 20.0, "unit": "%"}]},
                risks=[],
            )
            db.add(rep)
            db.commit()
            db.refresh(rep)
            rep_id = rep.id
        finally:
            db.close()

        regenerate_analysis(rep_id)
        db = SessionLocal()
        try:
            updated = db.query(Report).filter(Report.id == rep_id).first()
            assert updated.status == "done"
            assert updated.analysis and len(updated.analysis) > 20
        finally:
            db.close()
