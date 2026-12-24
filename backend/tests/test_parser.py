from app.parser.financial_extractor import extract_from_lines, split_line
from app.parser.utils import is_amount_token, normalize_name, parse_number


def test_parse_number():
    assert parse_number("1,234.56") == 1234.56
    assert parse_number("(1,234.56)") == -1234.56
    assert parse_number("-1,234.56") == -1234.56
    assert parse_number("—") is None
    assert parse_number("") is None


def test_is_amount_token():
    assert is_amount_token("59,295,822,956.44")
    assert is_amount_token("0.00")
    assert not is_amount_token("17")  # 附注编号
    assert not is_amount_token("七、1")


def test_normalize_name():
    assert normalize_name("一、营业总收入") == "营业总收入"
    assert normalize_name("其中：营业收入") == "营业收入"
    assert normalize_name("五、净利润（净亏损以“－”号填列）") == "净利润"
    assert normalize_name("所有者权益（或股东权益）合计") == "所有者权益合计"
    assert normalize_name("1.归属于母公司股东的净利润(净亏损以“-”号填列)") == "归属于母公司股东的净利润"
    assert normalize_name("减：所得税费用") == "所得税费用"
    assert normalize_name("货 币 资 金") == "货币资金"


def test_split_line():
    label, amounts = split_line("货币资金 七、1 59,295,822,956.44 58,274,318,733.23")
    assert label == ["货币资金", "七、1"]
    assert amounts == [59295822956.44, 58274318733.23]
    label, amounts = split_line("研发费用 — 1,000.00")
    assert amounts == [None, 1000.0]


def test_extract_from_lines_balance():
    lines = [
        "项目 附注 2024年12月31日 2023年12月31日",
        "流动资产：",
        "货币资金 七、1 59,295,822,956.44 58,274,318,733.23",
        "存货 7 46,486,977,233.08 46,421,138,568.81",
        "流动资产合计 230,000,000.00 220,000,000.00",
        "资产总计 298,944,579,918.96 272,699,660,092.25",
        "负债合计 54,700,000,000.00 46,500,000,000.00",
        "所有者权益（或股东权益）合计 244,244,579,918.96 226,199,660,092.25",
    ]
    r = extract_from_lines(lines, "balance")
    assert r["cash"] == (59295822956.44, 58274318733.23)
    assert r["inventory"][0] == 46486977233.08
    assert r["total_assets"][0] == 298944579918.96
    assert r["total_equity"][1] == 226199660092.25


def test_extract_wrapped_label():
    lines = [
        "购建固定资产、无形资产和其他长",
        "期资产支付的现金 4,673,000,000.00 2,619,000,000.00",
        "经营活动产生的现金流量净额 92,463,692,166.95 66,593,247,721.09",
    ]
    r = extract_from_lines(lines, "cashflow")
    assert r["capex"][0] == 4673000000.0
    assert r["operating_cash_flow"][0] == 92463692166.95


def test_extract_separate_number_line():
    lines = [
        "四、利润总额（亏损总额以“－”号",
        "114,755,261,605.08 119,638,578,194.46",
        "1.归属于母公司股东的净利润",
        "82,320,067,101.68 86,228,146,421.62",
    ]
    r = extract_from_lines(lines, "income")
    assert r["total_profit"] == (114755261605.08, 119638578194.46)
    assert r["parent_net_profit"] == (82320067101.68, 86228146421.62)


def test_extract_sandwiched_wrapped_label():
    lines = [
        "购建固定资产、无形资产和其他长期资产",
        "75,741,861,836 79,371,818,339 - -",
        "支付的现金",
    ]
    r = extract_from_lines(lines, "cashflow")
    assert r["capex"] == (75741861836.0, 79371818339.0)


def test_income_items():
    lines = [
        "一、营业总收入 174,144,069,958.25 150,560,330,316.45",
        "其中：营业收入 170,899,152,276.33 147,693,604,994.14",
        "二、营业总成本 54,000,000,000.00 46,000,000,000.00",
        "其中：营业成本 13,876,567,914.18 11,867,273,851.78",
        "五、净利润（净亏损以“－”号填列） 89,334,728,232.62 77,520,966,170.69",
        "1.持续经营净利润（净亏损以“－”号填列） 89,334,728,232.62 77,520,966,170.69",
        "1.归属于母公司股东的净利润（净亏损以“-”号填列） 86,228,146,421.62 74,734,071,550.75",
    ]
    r = extract_from_lines(lines, "income")
    assert r["revenue"][0] == 170899152276.33
    assert r["total_revenue"][0] == 174144069958.25
    assert r["operating_cost"][0] == 13876567914.18
    assert r["net_profit"][0] == 89334728232.62
    assert r["parent_net_profit"][0] == 86228146421.62
