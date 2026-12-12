from datetime import date
import io
import zipfile

import pandas as pd
import pytest

from scripts.backfill_index_history import merge_index_rows, verify_pr_archive


def _archive(member):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr(member, "MKT,SECURITY,CLOSE_PRICE\nY,Nifty 500,100\n")
    return stream.getvalue()


def test_pr_archive_member_date_must_match_requested_date():
    assert verify_pr_archive(_archive("pd111226.csv"), date(2026, 12, 11)) == "pd111226.csv"


def test_pr_archive_accepts_full_year_nse_filename():
    assert verify_pr_archive(_archive("pd03112025.csv"), date(2025, 11, 3)) == "pd03112025.csv"


def test_pr_archive_rejects_stale_previous_session():
    with pytest.raises(ValueError, match="mismatched"):
        verify_pr_archive(_archive("pd101226.csv"), date(2026, 12, 11))


def test_index_merge_is_idempotent_and_keeps_all_sessions():
    row = {"DATE": "2026-12-10", "INDEX": "Nifty 500", "PREV_CLOSE": 99,
           "OPEN": 100, "HIGH": 102, "LOW": 98, "CLOSE": 101,
           "HI_52_WK": 110, "LO_52_WK": 80, "CATEGORY": "Broad"}
    existing = pd.DataFrame([row])
    merged = merge_index_rows(existing, pd.DataFrame([row]))
    assert len(merged) == 1
    assert merged.iloc[0]["CLOSE"] == 101


def test_index_merge_rejects_conflicting_close():
    row = {"DATE": "2026-12-10", "INDEX": "Nifty 500", "PREV_CLOSE": 99,
           "OPEN": 100, "HIGH": 102, "LOW": 98, "CLOSE": 101,
           "HI_52_WK": 110, "LO_52_WK": 80, "CATEGORY": "Broad"}
    changed = {**row, "CLOSE": 105}
    with pytest.raises(ValueError, match="Conflicting"):
        merge_index_rows(pd.DataFrame([row]), pd.DataFrame([changed]))
