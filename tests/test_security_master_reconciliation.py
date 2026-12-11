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
