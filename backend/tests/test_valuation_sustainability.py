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
