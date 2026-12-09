import pandas as pd
import pytest

from scripts.phase4_fundamental_scoring import calculate_fundamental_scores, validate_fundamentals


def base_row(period, revenue, pat, cfo, debt=20, equity=100, roce=18,
             order=120, capex=10, capacity=2, status="VERIFIED"):
    return {
        "ISIN": "INE000A01000", "SYMBOL": "AAA", "BOARD": "MAIN_BOARD",
        "PERIOD_TYPE": "FY", "PERIOD_END": period,
        "STATEMENT_BASIS": "CONSOLIDATED", "CURRENCY_UNIT": "INR_CRORE", "REVENUE": revenue, "PAT": pat,
        "CFO": cfo, "TOTAL_DEBT": debt, "TOTAL_EQUITY": equity, "ROCE_PCT": roce,
        "ORDER_BOOK": order, "CAPEX": capex, "CAPACITY_ADDITION": capacity,
        "SOURCE_NAME": "NSE filing", "SOURCE_URL": "https://www.nseindia.com/",
        "REPORTED_DATE": period, "VERIFICATION_STATUS": status,
    }


def test_growth_and_scoring_use_prior_year_and_source_traceability():
    rows = [
        base_row("2024-03-31", 100, 10, 12),
        base_row("2025-03-31", 120, 15, 18),
    ]
    out = calculate_fundamental_scores(pd.DataFrame(rows))
    latest = out.iloc[-1]
    assert latest["REVENUE_GROWTH_YOY_PCT"] == pytest.approx(20)
    assert latest["PAT_GROWTH_YOY_PCT"] == pytest.approx(50)
    assert latest["SCORE_NORMALIZED"] > 0
    assert latest["SOURCE_NAME"] == "NSE filing"
    assert latest["SCORE_STATUS"] == "AVAILABLE"


def test_missing_metrics_are_not_scored_as_zero_and_coverage_is_visible():
    row = base_row("2025-03-31", 100, 10, None, debt=None, equity=None,
                   roce=None, order=None, capex=None, capacity=None)
    out = calculate_fundamental_scores(pd.DataFrame([row]))
    result = out.iloc[0]
    assert pd.isna(result["SCORE_DEBT_EQUITY"])
    assert pd.isna(result["SCORE_ROCE"])
    assert result["SCORE_STATUS"] == "INSUFFICIENT_DATA"
    assert result["DATA_COVERAGE_PCT"] < 60


def test_unverified_source_never_gets_available_status():
    row = base_row("2025-03-31", 100, 10, 12, status="UNVERIFIED")
    out = calculate_fundamental_scores(pd.DataFrame([row]))
    assert out.iloc[0]["SCORE_STATUS"] == "UNVERIFIED_SOURCE"


def test_board_categories_remain_separate_and_invalid_period_rejected():
    a = base_row("2025-03-31", 100, 10, 12)
    b = dict(a, ISIN="INE000B01000", SYMBOL="BBB", BOARD="SME")
    out = calculate_fundamental_scores(pd.DataFrame([a, b]))
    assert set(out["BOARD"]) == {"MAIN_BOARD", "SME"}
    bad = pd.DataFrame([dict(a, PERIOD_TYPE="MONTHLY")])
    with pytest.raises(ValueError, match="PERIOD_TYPE"):
        validate_fundamentals(bad)


def test_statement_basis_and_currency_unit_are_mandatory_and_validated():
    row = base_row("2025-03-31", 100, 10, 12)
    row["STATEMENT_BASIS"] = "MIXED"
    with pytest.raises(ValueError, match="STATEMENT_BASIS"):
        validate_fundamentals(pd.DataFrame([row]))
    row = base_row("2025-03-31", 100, 10, 12)
    row["CURRENCY_UNIT"] = ""
    with pytest.raises(ValueError, match="CURRENCY_UNIT"):
        validate_fundamentals(pd.DataFrame([row]))


def test_statement_basis_and_unit_are_preserved_in_scored_output():
    row = base_row("2025-03-31", 100, 10, 12)
    out = calculate_fundamental_scores(pd.DataFrame([row]))
    assert out.iloc[0]["STATEMENT_BASIS"] == "CONSOLIDATED"
    assert out.iloc[0]["CURRENCY_UNIT"] == "INR_CRORE"


def test_growth_never_compares_standalone_with_consolidated_or_mixed_units():
    consolidated_prior = base_row("2024-03-31", 100, 10, 12)
    standalone_current = base_row("2025-03-31", 200, 30, 35)
    standalone_current["STATEMENT_BASIS"] = "STANDALONE"
    crore_prior = base_row("2024-03-31", 100, 10, 12)
    crore_current = base_row("2025-03-31", 250, 35, 40)
    crore_current["CURRENCY_UNIT"] = "INR_LAKH"
    out = calculate_fundamental_scores(pd.DataFrame([
        consolidated_prior, standalone_current, crore_prior, crore_current
    ]))
    standalone = out[(out["PERIOD_END"] == "2025-03-31") & (out["STATEMENT_BASIS"] == "STANDALONE")].iloc[0]
    lakh = out[(out["PERIOD_END"] == "2025-03-31") & (out["CURRENCY_UNIT"] == "INR_LAKH")].iloc[0]
    assert pd.isna(standalone["REVENUE_GROWTH_YOY_PCT"])
    assert pd.isna(lakh["REVENUE_GROWTH_YOY_PCT"])
