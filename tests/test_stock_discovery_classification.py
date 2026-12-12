import pandas as pd
import pytest

from scripts.stock_discovery import apply_verified_classification


def _mapping():
    return pd.DataFrame([
        {"SECURITY_ID": "SEC1", "SECTOR_ID": "BANKS", "INDUSTRY_ID": "BANK",
         "THEME_IDS": "FINANCE", "MARKET_CAP_GROUP": "MID",
         "EFFECTIVE_FROM": "2026-01-01", "EFFECTIVE_TO": "2026-06-30",
         "VERIFICATION_STATUS": "VERIFIED", "SOURCE": "official"},
        {"SECURITY_ID": "SEC1", "SECTOR_ID": "BANKS", "INDUSTRY_ID": "BANK",
         "THEME_IDS": "FINANCE", "MARKET_CAP_GROUP": "MID",
         "EFFECTIVE_FROM": "2026-07-01", "EFFECTIVE_TO": None,
         "VERIFICATION_STATUS": "VERIFIED", "SOURCE": "official"},
    ])


def test_classification_vector_lookup_respects_effective_dates_and_missing_security():
    rows = pd.DataFrame([
        {"SECURITY_ID": "SEC1", "AS_OF_DATE": "2026-03-01"},
        {"SECURITY_ID": "SEC1", "AS_OF_DATE": "2026-08-01"},
        {"SECURITY_ID": "SEC1", "AS_OF_DATE": "2025-12-31"},
        {"SECURITY_ID": "SEC2", "AS_OF_DATE": "2026-08-01"},
    ])
    out = apply_verified_classification(rows, _mapping())
    assert out["CLASSIFICATION_STATUS"].tolist() == [
        "VERIFIED", "VERIFIED", "PENDING VERIFICATION", "PENDING VERIFICATION"
    ]
    assert out["SECTOR_ID"].tolist()[:2] == ["BANKS", "BANKS"]
    assert out["SECTOR_ID"].tolist()[2:] == ["NOT AVAILABLE", "NOT AVAILABLE"]


def test_classification_rejects_overlapping_verified_intervals():
    mapping = _mapping()
    mapping.loc[1, "EFFECTIVE_FROM"] = "2026-06-30"
    with pytest.raises(ValueError, match="Overlapping verified classification"):
        apply_verified_classification(
            pd.DataFrame([{"SECURITY_ID": "SEC1", "AS_OF_DATE": "2026-07-01"}]),
            mapping,
        )
