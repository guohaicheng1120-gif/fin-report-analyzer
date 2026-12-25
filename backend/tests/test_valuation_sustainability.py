from app.analysis.sustainability import evaluate_sustainability
from app.analysis.valuation import compute_valuation


def test_sustainability_high():
    merged = {
        2022: {"revenue": 100e8, "operating_cost": 60e8, "net_profit": 20e8, "operating_cash_flow": 22e8, "total_equity": 100e8, "parent_equity": 100e8, "parent_net_profit": 20e8, "capex": 5e8},
        2023: {"revenue": 120e8, "operating_cost": 72e8, "net_profit": 25e8, "operating_cash_flow": 26e8, "total_equity": 120e8, "parent_equity": 120e8, "parent_net_profit": 25e8, "capex": 6e8},
        2024: {"revenue": 145e8, "operating_cost": 86e8, "net_profit": 31e8, "operating_cash_flow": 34e8, "total_equity": 145e8, "parent_equity": 145e8, "parent_net_profit": 31e8, "capex": 7e8},
        2025: {"revenue": 172e8, "operating_cost": 102e8, "net_profit": 38e8, "operating_cash_flow": 40e8, "total_equity": 175e8, "parent_equity": 175e8, "parent_net_profit": 38e8, "capex": 8e8},
    }
    res = evaluate_sustainability("600000", "测试龙头", merged)
    assert res["enough_years"] is True
    assert res["score"] >= 75
    assert res["level"] == "high"
    assert res["revenue_cagr"] > 15
    assert res["net_profit_cagr"] > 20
    assert res["cumulative_cash_to_profit"] >= 1.0


def test_valuation_offline_manual_math():
    fin = {
        "revenue": 1000e8,
        "net_profit": 200e8,
        "parent_net_profit": 200e8,
        "total_equity": 800e8,
        "parent_equity": 800e8,
    }
    res = compute_valuation(
        stock_code="600519",
        company_name="测试公司",
        latest_financials=fin,
        profit_cagr_3y=20.0,
        manual_price=100.0,
        manual_total_shares_yi=40.0,  # 总市值 = 4000 亿
        manual_dividend=3.0,          # 股息率 = 3%
        fetch_market=False,
    )
    assert res["quote"]["market_cap_yi"] == 4000.0
    assert res["metrics"]["pe_ttm"] == 20.0
    assert res["metrics"]["pb"] == 5.0
    assert res["metrics"]["ps"] == 4.0
    assert res["metrics"]["dividend_yield"] == 3.0
    assert res["metrics"]["peg"] == 1.0  # PE 20 / CAGR 20%


def test_valuation_dcf_and_us_quote_parser():
    from app.analysis.valuation import _parse_qt_us_line

    # 两阶段 DCF 离线精确核验
    fin = {
        "revenue": 1000e8,
        "net_profit": 200e8,
        "parent_net_profit": 200e8,
        "total_equity": 800e8,
        "parent_equity": 800e8,
        "operating_cash_flow": 250e8,
        "capex": 50e8,  # FCF = 200 亿
        "cash": 100e8,
    }
    res = compute_valuation(
        stock_code="600519",
        company_name="测试龙头",
        latest_financials=fin,
        profit_cagr_3y=10.0,
        manual_price=100.0,
        manual_total_shares_yi=40.0,
        fetch_market=False,
        wacc_pct=9.0,
        growth_5y_pct=8.0,
        terminal_growth_pct=2.5,
    )
    assert res["dcf"]["applicable"] is True
    assert res["dcf"]["fcf_yi"] == 200.0
    assert res["dcf"]["intrinsic_price"] > 80.0
    assert res["dcf"]["margin_of_safety_pct"] is not None

    # 跨币种（CNY 财报 vs USD 股价）自动跳过 DCF 避免汇率混除
    res_cross = compute_valuation(
        stock_code="BABA",
        company_name="Alibaba",
        latest_financials=fin,
        manual_price=90.0,
        manual_total_shares_yi=25.0,
        fetch_market=False,
        report_currency="CNY",
    )
    assert res_cross["quote_currency"] == "USD"
    assert res_cross["dcf"]["applicable"] is False

    # 腾讯美股实时行情解析
    sample_parts = [""] * 55
    sample_parts[1] = "苹果"
    sample_parts[2] = "AAPL.OQ"
    sample_parts[3] = "230.50"
    sample_parts[30] = "2026-12-25 16:00:00"
    sample_parts[39] = "32.10"
    sample_parts[45] = "35000.0"
    sample_parts[51] = "40.2"
    sample_parts[52] = "0.45"
    parsed = _parse_qt_us_line('v_usAAPL="' + "~".join(sample_parts) + '";')
    assert parsed is not None
    assert parsed["SECURITY_CODE"] == "AAPL"
    assert parsed["CLOSE_PRICE"] == 230.50
    assert parsed["PE_TTM"] == 32.10
    assert parsed["DIV_YIELD_PCT"] == 0.45


def test_bilingual_rag_verifier_risk_and_excel():
    import io
    from openpyxl import load_workbook
    from app.analysis.risk import detect_risks
    from app.llm.retriever import Retriever
    from app.llm.service import verify_analysis_citations
    from app.models import Report
    from app.services.excel_export import build_report_xlsx

    # 1. 中文问题检索英文 10-K 片段（跨语言同义词扩展 + 小写归一化）
    en_chunks = [
        (12, "Research and development expenses increased 15% to $31.4 billion driven by AI chips."),
        (25, "Risk factors include intense competition and macroeconomic uncertainty."),
    ]
    ret = Retriever(en_chunks)
    hits_rd = ret.search("公司的研发投入和人工智能进展如何？", k=2, use_hybrid=False)
    assert hits_rd and hits_rd[0]["page"] == 12
    hits_risk = ret.search("主要风险因素有哪些？", k=2, use_hybrid=False)
    assert hits_risk and hits_risk[0]["page"] == 25

    # 2. 多币种防幻觉核验器支持“亿美元”与千分位逗号
    md_usd = "公司营业收入达 4,161.61 亿美元（第28页），净利润 1,120.10 亿美元，ROE 为 142.26%。"
    ver = verify_analysis_citations(
        md_usd,
        {"revenue": {"current": 4161.61e8}, "net_profit": {"current": 1120.10e8}},
        [{"key": "roe", "value": 142.26}],
        page_count=90,
        currency="USD",
    )
    assert ver["status"] == "verified"
    assert ver["matched_metrics"] == 3

    # 3. 金融企业自动豁免资产负债率误报；非金融企业识别少数股东损益偏高与利息覆盖偏低
    bank_risks = detect_risks(
        {"net_profit": 100e8, "parent_net_profit": 99e8, "operating_cash_flow": 50e8},
        {},
        {"debt_ratio": 89.8, "roe": 13.0},
        is_financial=True,
    )
    assert all("资产负债率" not in r["title"] for r in bank_risks)

    nf_risks = detect_risks(
        {"net_profit": 100e8, "parent_net_profit": 50e8, "operating_cash_flow": 100e8, "capex": 200e8},
        {},
        {"interest_coverage": 1.2, "debt_ratio": 40.0},
        is_financial=False,
        currency="USD",
    )
    titles = [r["title"] for r in nf_risks]
    assert "少数股东损益占比偏高" in titles
    assert "利息保障倍数偏低" in titles
    assert "资本开支高企致自由现金流为负" in titles

    # 4. 5-Sheet Excel 导出（含修复后的关联方关系/交易字段 + Sheet 5 AI 研报）
    rep = Report(
        filename="AAPL_2026.pdf",
        storage_key="sec/aapl.json",
        company_name="Apple Inc.",
        stock_code="AAPL",
        year=2026,
        page_count=80,
        unit="USD",
        financials={"currency": "USD", "checks": [], "items": {"revenue": {"statement": "income", "name": "营业收入", "current": 4161e8, "previous": 3910e8}}},
        indicators={"items": [], "scores": {"profitability": 95}},
        risks=[],
        business_profile={"summary": "消费电子龙头", "products": [], "related_parties": [{"name": "Foxconn", "relationship": "核心代工", "transaction_type": "制造采购", "amount": "500亿美元", "page": 10}]},
        analysis="公司营业收入 4161.00 亿美元（第28页）。",
    )
    xlsx_bytes = build_report_xlsx(rep)
    wb = load_workbook(io.BytesIO(xlsx_bytes))
    assert len(wb.sheetnames) == 5
    assert "亿美元" in str(wb["三大财务报表"]["C1"].value)
    ws4_vals = [cell.value for row in wb["业务与关联方"].iter_rows() for cell in row if cell.value]
    assert "核心代工" in ws4_vals
    assert any("制造采购" in str(v) for v in ws4_vals)
