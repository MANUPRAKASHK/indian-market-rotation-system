import pandas as pd
import pytest

from scripts.validate_bse_candidate_codes import validate


def candidate_rows():
    return pd.DataFrame([
        {"BSE_SCRIP_CODE": "100325", "ISIN": "INE002A01018", "BSE_SYMBOL": "RELIANCE#"},
        {"BSE_SCRIP_CODE": "500325", "ISIN": "INE002A01018", "BSE_SYMBOL": "RELIANCE"},
        {"BSE_SCRIP_CODE": "500001", "ISIN": "INE000A01000", "BSE_SYMBOL": "AAA"},
    ])


def bhavcopy_rows(codes=("500325",)):
    return pd.DataFrame([
        {"TradDt": "2026-12-10", "FinInstrmId": c, "ISIN": isin,
         "TckrSymb": sym, "ClsPric": "100.00"}
        for c, isin, sym in [
            (codes[0], "INE002A01018", "RELIANCE"),
            ("500001", "INE000A01000", "AAA"),
        ]
    ])


def test_duplicate_isin_resolves_only_current_bhavcopy_code():
    result, summary = validate(candidate_rows(), bhavcopy_rows(), "20261210")
    reliance = result[result["ISIN"].eq("INE002A01018")]
    assert reliance["DUPLICATE_ISIN_GROUP_STATUS"].eq(
        "ONE_CANDIDATE_CODE_CONFIRMED_IN_CURRENT_BHAVCOPY"
    ).all()
    assert reliance.loc[reliance["BSE_SCRIP_CODE"].eq("500325"), "BHAVCOPY_CODE_MATCH"].item()
    assert not reliance.loc[reliance["BSE_SCRIP_CODE"].eq("100325"), "BHAVCOPY_CODE_MATCH"].item()
    assert summary["duplicate_isin_groups"] == 1


def test_both_duplicate_codes_in_bhavcopy_remain_ambiguous():
    bh = pd.DataFrame([
        {"TradDt": "2026-12-10", "FinInstrmId": c, "ISIN": "INE002A01018", "ClsPric": "100"}
        for c in ("100325", "500325")
    ] + [
        {"TradDt": "2026-12-10", "FinInstrmId": "500001", "ISIN": "INE000A01000", "ClsPric": "10"}
    ])
    result, _ = validate(candidate_rows(), bh, "20261210")
    group = result[result["ISIN"].eq("INE002A01018")]
    assert group["DUPLICATE_ISIN_GROUP_STATUS"].eq(
        "MULTIPLE_CANDIDATE_CODES_PRESENT_IN_CURRENT_BHAVCOPY"
    ).all()


def test_neither_duplicate_code_in_bhavcopy_is_not_guessed():
    bh = pd.DataFrame([
        {"TradDt": "2026-12-10", "FinInstrmId": "500999", "ISIN": "INE002A01018", "ClsPric": "100"},
        {"TradDt": "2026-12-10", "FinInstrmId": "500001", "ISIN": "INE000A01000", "ClsPric": "10"},
    ])
    result, _ = validate(candidate_rows(), bh, "20261210")
    group = result[result["ISIN"].eq("INE002A01018")]
    assert group["DUPLICATE_ISIN_GROUP_STATUS"].eq(
        "BHAVCOPY_HAS_ISIN_BUT_NOT_CANDIDATE_CODE"
    ).all()


def test_wrong_bhavcopy_date_is_rejected():
    with pytest.raises(ValueError, match="date mismatch"):
        validate(candidate_rows(), bhavcopy_rows(), "20261211")


import json
from scripts.validate_nse_candidate_codes import validate as validate_nse, parse_bhavcopy_zip


def nse_candidates():
    identities = [
        {"CODE": "1330", "SYMBOL": "HDFC", "NAME": "HDFC LTD", "SERIES": "EQ"},
        {"CODE": "4611", "SYMBOL": "HDFC", "NAME": "HDFC LTD", "SERIES": "BE"},
    ]
    return pd.DataFrame([{
        "ISIN": "INE001A01036",
        "NSE_MATCH_COUNT": "2",
        "NSE_IDENTITY_CANDIDATES_JSON": json.dumps(identities),
    }])


def nse_daily(codes=("1330",)):
    rows = [
        {"TradDt": "2026-12-10", "FinInstrmId": code, "ISIN": "INE001A01036", "ClsPric": "100"}
        for code in codes
    ]
    return pd.DataFrame(rows)


def test_nse_ambiguous_isin_resolves_only_exact_daily_code_isin_pair():
    result, summary = validate_nse(nse_candidates(), nse_daily(), "20261210")
    row = result.iloc[0]
    assert row["NSE_DUPLICATE_GROUP_STATUS"] == "ONE_NSE_CANDIDATE_CODE_CONFIRMED_IN_CURRENT_BHAVCOPY"
    assert row["NSE_BHAVCOPY_MATCHED_CODES"] == "1330"
    assert summary["ambiguous_nse_isin_groups"] == 1


def test_nse_multiple_candidate_codes_in_daily_file_remain_ambiguous():
    result, _ = validate_nse(nse_candidates(), nse_daily(("1330", "4611")), "20261210")
    assert result.iloc[0]["NSE_DUPLICATE_GROUP_STATUS"] == "MULTIPLE_NSE_CANDIDATE_CODES_PRESENT_IN_CURRENT_BHAVCOPY"


def test_nse_isin_present_but_candidate_codes_absent_is_not_guessed():
    result, _ = validate_nse(nse_candidates(), nse_daily(("9999",)), "20261210")
    assert result.iloc[0]["NSE_DUPLICATE_GROUP_STATUS"] == "BHAVCOPY_HAS_ISIN_BUT_NOT_NSE_CANDIDATE_CODE"


def test_nse_wrong_bhavcopy_date_is_rejected():
    with pytest.raises(ValueError, match="date mismatch"):
        validate_nse(nse_candidates(), nse_daily(), "20261211")


from scripts.validate_nse_candidate_lookback import validate_lookback


def lookback_candidates():
    details = [
        {"CODE": "1330", "SYMBOL": "HDFC", "NAME": "HDFC LTD", "SERIES": "EQ"},
        {"CODE": "4611", "SYMBOL": "HDFC", "NAME": "HDFC LTD-DEPO", "SERIES": "BE"},
    ]
    return pd.DataFrame([
        {"BSE_SCRIP_CODE": "500001", "ISIN": "INE001A01036",
         "NSE_MATCH_COUNT": "2", "NSE_IDENTITY_CANDIDATES_JSON": json.dumps(details)},
        {"BSE_SCRIP_CODE": "500002", "ISIN": "INE002A01018",
         "NSE_MATCH_COUNT": "2", "NSE_IDENTITY_CANDIDATES_JSON": json.dumps(details)},
        {"BSE_SCRIP_CODE": "500003", "ISIN": "INE002A01018",
         "NSE_MATCH_COUNT": "2", "NSE_IDENTITY_CANDIDATES_JSON": json.dumps(details)},
    ])


def lookback_day(code, isin="INE001A01036", date="2026-12-10"):
    return pd.DataFrame([{
        "TradDt": date, "FinInstrmId": code, "ISIN": isin, "ClsPric": "100"
    }])


def test_lookback_observes_one_candidate_code_and_excludes_bse_duplicate_groups():
    candidates = lookback_candidates()
    daily = {
        "20261209": lookback_day("1330", date="2026-12-09"),
        "20261210": lookback_day("1330"),
    }
    result, summary = validate_lookback(candidates, daily)
    assert len(result) == 1
    assert result.iloc[0]["NSE_CODES_OBSERVED"] == "1330"
    assert result.iloc[0]["NSE_IDENTITY_LOOKBACK_STATUS"] == "ONE_NSE_CANDIDATE_CODE_OBSERVED_IN_LOOKBACK"
    assert summary["ambiguous_nse_candidate_rows"] == 1


def test_lookback_keeps_multiple_codes_observed_on_different_days():
    candidates = lookback_candidates().iloc[:1]
    daily = {
        "20261209": lookback_day("1330", date="2026-12-09"),
        "20261210": lookback_day("4611"),
    }
    result, _ = validate_lookback(candidates, daily)
    assert result.iloc[0]["NSE_CODES_OBSERVED"] == "1330|4611"
    assert result.iloc[0]["NSE_IDENTITY_LOOKBACK_STATUS"] == "MULTIPLE_NSE_CANDIDATE_CODES_OBSERVED_IN_LOOKBACK"


def test_lookback_does_not_guess_when_no_candidate_code_appears():
    candidates = lookback_candidates().iloc[:1]
    daily = {"20261210": lookback_day("9999")}
    result, _ = validate_lookback(candidates, daily)
    assert result.iloc[0]["NSE_IDENTITY_LOOKBACK_STATUS"] == "NO_NSE_CANDIDATE_CODE_OBSERVED_IN_LOOKBACK"
