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


def test_pwc_heading_spaced_parens_and_wrapped_parent_net_profit():
    from app.parser.financial_extractor import SECTION_RULES, _is_heading, normalize_signs, run_checks

    # 美的集团 PwC 格式：年份前缀标题 + 括号内空格负数 + 换行拆分的归母净利润 + 括号负成本/税费
    assert _is_heading("2025 年度合并及公司利润表", SECTION_RULES["income"]["start"])
    assert _is_heading("公司资产负债表", SECTION_RULES["balance"]["end"])

    lbl, amts = split_line("投资活动使用的现金流量净额 (197,463,109 ) (125,663,832 )")
    assert amts == [-197463109.0, -125663832.0]
    cf = extract_from_lines([
        "投资活动使用的现金流量净额 (197,463,109 ) (125,663,832 )",
        "筹资活动(使用)/产生的现金流量净额 (22,742,008) (31,514,441)",
    ], "cashflow")
    assert cf["investing_cash_flow"] == (-197463109.0, -125663832.0)
    assert cf["financing_cash_flow"] == (-22742008.0, -31514441.0)

    # 换行拆分“归属于母公司股东的\n净利润”不被已提取的“净利润”截断，且空行小标题“营业收入”不误吞下行“利息收入”
    inc_midea = extract_from_lines([
        "一、营业总收入 456,451,731 407,149,600",
        "减：营业成本 四(49) (335,989,528) (299,584,935)",
        "三、利润总额 53,085,343 46,689,746",
        "减：所得税(费用)/贷项 四(62) (8,565,147) (7,932,532)",
        "四、净利润 44,520,196 38,757,214",
        "(二)按所有权归属分类",
        "归属于母公司股东的",
        "净利润 43,945,411 38,537,237",
    ], "income")
    assert inc_midea["parent_net_profit"] == (43945411.0, 38537237.0)
    assert inc_midea["income_tax"] == (-8565147.0, -7932532.0)

    # 招商银行格式：小标题“营业收入”后紧跟“利息收入”，不得把利息收入误认为营业收入合计
    inc_bank = extract_from_lines([
        "营业收入",
        "利息收入 42 374,271 375,610",
        "营业收入合计 337,488 339,123",
        "利润总额 178,652 176,618",
        "减：所得税费用 52 (29,093) (28,612)",
        "净利润 149,559 148,006",
        "本行股东的净利润 148,391 146,602",
    ], "income")
    assert inc_bank["revenue"] == (337488.0, 339123.0)
    assert inc_bank["parent_net_profit"] == (148391.0, 146602.0)

    # normalize_signs 自动将 PwC 负成本/负税费还原为标准正号，且不误伤真实所得税贷项
    v = {
        "total_assets": {"current": 1000.0},
        "total_liabilities": {"current": 600.0},
        "total_equity": {"current": 400.0},
        "current_assets": {"current": 500.0},
        "operating_cost": {"current": -335.0, "previous": -300.0},
        "total_profit": {"current": 530.0, "previous": 466.0},
        "income_tax": {"current": -85.0, "previous": -79.0},
        "net_profit": {"current": 445.0, "previous": 387.0},
        "capex": {"current": -34.0, "previous": -30.0},
    }
    normalize_signs(v)
    assert v["operating_cost"]["current"] == 335.0
    assert v["income_tax"]["current"] == 85.0
    assert v["capex"]["current"] == 34.0
    assert all(c["passed"] is True for c in run_checks(v))

    # 真实所得税贷项（标准口径：profit=100, tax=-10, net=110）保持负号不被反转
    v_credit = {
        "total_profit": {"current": 100.0, "previous": None},
        "income_tax": {"current": -10.0, "previous": None},
        "net_profit": {"current": 110.0, "previous": None},
    }
    normalize_signs(v_credit)
    assert v_credit["income_tax"]["current"] == -10.0
