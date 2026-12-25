from app.analysis.indicators import (
    CATEGORIES,
    INDICATORS,
    build_indicator_table,
    compute_altman_z,
    compute_cagr,
    compute_dupont,
    compute_indicators,
    compute_scores,
    detect_financial_company,
)
from app.analysis.risk import detect_risks
from app.llm.service import verify_analysis_citations

CUR = {
    "cash": 50.0, "accounts_receivable": 20.0, "inventory": 30.0, "current_assets": 150.0,
    "fixed_assets": 100.0, "total_assets": 300.0,
    "current_liabilities": 100.0, "total_liabilities": 180.0, "total_equity": 120.0, "parent_equity": 110.0,
    "revenue": 200.0, "operating_cost": 150.0, "operating_profit": 25.0, "total_profit": 24.0,
    "interest_expense": 4.0, "net_profit": 20.0, "parent_net_profit": 18.0,
    "selling_expense": 5.0, "admin_expense": 5.0, "operating_cash_flow": 8.0, "capex": 3.0,
}
PREV = {
    "accounts_receivable": 10.0, "inventory": 20.0, "current_assets": 130.0, "total_assets": 260.0,
    "total_equity": 100.0, "parent_equity": 90.0, "revenue": 180.0, "operating_cost": 120.0, "net_profit": 40.0,
}


def test_indicator_count():
    # 技术指标：五类共不少于 25 项（任务书最终版要求）
    assert len(INDICATORS) >= 25
    assert {i.category for i in INDICATORS} == set(CATEGORIES)


def test_interest_coverage_cagr_and_dupont():
    v = compute_indicators(CUR, PREV)
    # 利息保障倍数 = (24 + 4) / 4 = 7.0
    assert v["interest_coverage"] == 7.0
    assert v["financial_leverage"] == 2.5
    # 三年复合增速：100 -> 133.1 = 10%
    assert abs(compute_cagr(133.1, 100.0, 3) - 10.0) < 0.01
    # 杜邦恒等式：ROE = 销售净利率 × 总资产周转率 × 权益乘数
    dp = compute_dupont(CUR, PREV)
    c = dp["current"]
    assert abs(c["roe"] - c["check_product"]) < 0.05
    assert c["roe"] == round(20 / 110 * 100, 2)


def test_indicator_values():
    v = compute_indicators(CUR, PREV)
    assert v["current_ratio"] == 1.5
    assert v["quick_ratio"] == 1.2
    assert v["debt_ratio"] == 60.0
    assert v["gross_margin"] == 25.0
    assert v["net_margin"] == 10.0
    assert v["roe"] == round(18 / 100 * 100, 4)  # 平均归母净资产 = (110+90)/2
    assert v["total_asset_turnover"] == round(200 / 280, 4)
    assert v["revenue_growth"] == round(20 / 180 * 100, 4)
    assert v["net_profit_growth"] == -50.0
    assert v["cash_to_profit"] == 0.4
    assert v["free_cash_flow"] == round(5 / 1e8, 4)


def test_missing_values_return_none():
    v = compute_indicators({"revenue": 100.0}, {})
    assert v["current_ratio"] is None
    assert v["revenue_growth"] is None


def test_scores_range():
    s = compute_scores(compute_indicators(CUR, PREV))
    assert set(s) == set(CATEGORIES)
    assert all(x is None or 0 <= x <= 100 for x in s.values())


def test_risks():
    v = compute_indicators(CUR, PREV)
    titles = [r["title"] for r in detect_risks(CUR, PREV, v)]
    assert "净利润大幅下滑" in titles
    assert "盈利质量偏低" in titles
    assert "应收账款增速显著快于收入" in titles


def test_financial_company_na_indicators():
    bank_cur = {"total_assets": 10000.0, "total_liabilities": 9000.0, "total_equity": 1000.0, "revenue": 300.0, "net_profit": 100.0}
    assert detect_financial_company("招商银行", "招商银行股份有限公司", bank_cur) is True
    assert detect_financial_company("贵州茅台", "贵州茅台酒股份有限公司", CUR) is False
    rows = {r["key"]: r for r in build_indicator_table(bank_cur, {}, is_financial=True)}
    assert rows["current_ratio"]["applicable"] is False
    assert rows["current_ratio"]["na_reason"] == "金融业不适用"
    assert rows["inventory_turnover"]["applicable"] is False
    assert rows["roe"]["applicable"] is True

    # 多币种自由现金流单位自适应
    usd_rows = {r["key"]: r for r in build_indicator_table(CUR, PREV, is_financial=False, currency="USD")}
    assert usd_rows["free_cash_flow"]["unit"] == "亿美元"


def test_altman_z_score_and_financial_na():
    z = compute_altman_z(CUR, is_financial=False)
    assert z["applicable"] is True
    assert isinstance(z["score"], float)
    assert z["zone"] in ("安全区", "灰色预警区", "高风险区")
    z_fin = compute_altman_z(CUR, is_financial=True)
    assert z_fin["applicable"] is False
    assert z_fin["score"] is None


def test_analysis_citation_verifier():
    fin = {
        "revenue": {"current": 1500e8},
        "net_profit": {"current": 800e8},
    }
    inds = [{"key": "roe", "value": 32.5}, {"key": "gross_margin", "value": 91.8}]
    md_ok = "本公司营业收入达到 1500.00 亿元（第58页），净利润 800.00 亿元，毛利率 91.80%，ROE 为 32.50%（第12页）。"
    res = verify_analysis_citations(md_ok, fin, inds, page_count=150)
    assert res["status"] == "verified"
    assert res["valid_page_citations"] == 2
    assert res["matched_metrics"] == 4

    md_bad = "本公司营业收入达到 9999.00 亿元（第999页）。"
    res_bad = verify_analysis_citations(md_bad, fin, inds, page_count=150)
    assert res_bad["status"] == "warning"
    assert 999 in res_bad["invalid_pages"]


def test_pdf_highlight_wrapped_cell_no_false_positive():
    from app.services.pdf_preview import _extract_fallback_terms, _match_words_in_group

    cell_match = [
        {"text": "互联网应", "x0": 10, "top": 10, "x1": 50, "bottom": 20},
        {"text": "用渠道服", "x0": 10, "top": 22, "x1": 50, "bottom": 32},
        {"text": "务收入", "x0": 10, "top": 34, "x1": 40, "bottom": 44},
    ]
    cell_unrelated = [
        {"text": "融资租赁", "x0": 10, "top": 100, "x1": 50, "bottom": 110},
        {"text": "服务", "x0": 10, "top": 112, "x1": 30, "bottom": 122},
    ]
    assert len(_match_words_in_group(cell_match, "互联网应用渠道服务")) == 3
    assert _match_words_in_group(cell_unrelated, "互联网应用渠道服务") == []
    # 智能特征词兜底：“AI智能体”应提取出高辨识度专词“智能体”，而非“服务”等泛词
    assert "智能体" in _extract_fallback_terms("ai智能体")
    assert "服务" not in _extract_fallback_terms("互联网应用渠道服务")


def test_cninfo_fuzzy_stock_search():
    from app.services.cninfo import fuzzy_search_in_list

    mock_stocks = [
        {"code": "600519", "name": "贵州茅台", "name_low": "贵州茅台", "org_id": "gssh0600519", "pinyin": "gzmt", "exchange": "sse"},
        {"code": "300750", "name": "宁德时代", "name_low": "宁德时代", "org_id": "GD165627", "pinyin": "ndsd", "exchange": "szse"},
        {"code": "601728", "name": "中国电信", "name_low": "中国电信", "org_id": "gshk0000728", "pinyin": "zgdx", "exchange": "sse"},
        {"code": "600036", "name": "招商银行", "name_low": "招商银行", "org_id": "gssh0600036", "pinyin": "zsyh", "exchange": "sse"},
        {"code": "688981", "name": "中芯国际", "name_low": "中芯国际", "org_id": "gshk0000981", "pinyin": "zxgj", "exchange": "sse"},
    ]
    # 别名俗称
    assert fuzzy_search_in_list(mock_stocks, "宁王")[0]["code"] == "300750"
    assert fuzzy_search_in_list(mock_stocks, "招行")[0]["code"] == "600036"
    # 冗余后缀清洗
    assert fuzzy_search_in_list(mock_stocks, "贵州茅台股份有限公司")[0]["code"] == "600519"
    assert fuzzy_search_in_list(mock_stocks, "中国电信年报")[0]["code"] == "601728"
    # 跳字子序列
    assert fuzzy_search_in_list(mock_stocks, "贵茅")[0]["code"] == "600519"
    # 错别字容错纠偏
    assert fuzzy_search_in_list(mock_stocks, "贵洲茅台")[0]["code"] == "600519"
    assert fuzzy_search_in_list(mock_stocks, "宁得时代")[0]["code"] == "300750"
    # 行业主题热词
    assert fuzzy_search_in_list(mock_stocks, "白酒")[0]["code"] == "600519"
    assert fuzzy_search_in_list(mock_stocks, "半导体")[0]["code"] == "688981"


def test_sec_us_fuzzy_and_english_pdf_lines():
    from app.parser.financial_extractor import extract_from_lines
    from app.services.sec_edgar import fuzzy_search_us_list

    mock_us = [
        {"ticker": "AAPL", "ticker_low": "aapl", "cik": "0000320193", "name": "Apple Inc.", "name_low": "apple inc."},
        {"ticker": "NVDA", "ticker_low": "nvda", "cik": "0001045810", "name": "NVIDIA CORP", "name_low": "nvidia corp"},
        {"ticker": "TSLA", "ticker_low": "tsla", "cik": "0001318605", "name": "Tesla, Inc.", "name_low": "tesla, inc."},
    ]
    assert fuzzy_search_us_list(mock_us, "苹果")[0]["ticker"] == "AAPL"
    assert fuzzy_search_us_list(mock_us, "英伟达")[0]["ticker"] == "NVDA"
    assert fuzzy_search_us_list(mock_us, "tesla")[0]["ticker"] == "TSLA"

    en_income_lines = [
        "Total net sales $391,035 $383,285",
        "Cost of sales 210,352 214,137",
        "Operating income 123,216 114,301",
        "Net income 93,736 96,995",
    ]
    found = extract_from_lines(en_income_lines, "income")
    assert found["revenue"] == (391035.0, 383285.0)
    assert found["operating_cost"] == (210352.0, 214137.0)
    assert found["operating_profit"] == (123216.0, 114301.0)
    assert found["net_profit"] == (93736.0, 96995.0)


def test_sec_currency_detection_and_english_bank_detection():
    from app.services.cninfo import _YEAR_RE
    from app.services.sec_edgar import _detect_primary_currency

    # 英文银行自动识别为金融企业（如 JPMorgan Chase）
    assert detect_financial_company("JPMORGAN CHASE & CO", "JPMorgan Chase & Co.", {"total_assets": 4e12}) is True
    assert detect_financial_company("NVIDIA CORP", "NVIDIA Corporation", CUR) is False

    # 巨潮年报标题正则同时兼容“2025年年度报告”与“2025年度报告”
    assert _YEAR_RE.search("招商银行股份有限公司2025年度报告").group(1) == "2025"
    assert _YEAR_RE.search("贵州茅台2025年年度报告").group(1) == "2025"

    # 主币种识别：中概股/台积电同时含多期 CNY/TWD 年报与单期 USD 便利折算时，优先选主币种
    mock_facts = {
        "us-gaap": {
            "Assets": {
                "units": {
                    "CNY": [{"form": "20-F"}, {"form": "20-F"}, {"form": "20-F"}],
                    "USD": [{"form": "20-F"}],
                }
            }
        }
    }
    assert _detect_primary_currency(mock_facts) == "CNY"
