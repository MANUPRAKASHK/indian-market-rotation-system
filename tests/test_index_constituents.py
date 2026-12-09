from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from validate_index_constituents import validate_rows, load_rows, DEFAULT_SNAPSHOTS


def row(**overrides):
    data = {
        "snapshot_id": "snap1", "index_name": "Nifty Chemicals",
        "index_type": "SECTOR", "company_name": "Solar Industries India Ltd.",
        "industry": "Chemicals", "symbol": "SOLARINDS", "series": "EQ",
        "isin": "INE343H01029", "observed_at": "2026-12-09",
        "as_of_date": "", "effective_from": "", "effective_to": "",
        "membership_status": "SNAPSHOT_DATE_UNKNOWN",
        "source_type": "user_supplied", "source_reference": "user_provided_chat",
    }
    data.update(overrides)
    return data


def test_seed_snapshot_files_validate_and_keep_multiple_memberships():
    rows = load_rows(DEFAULT_SNAPSHOTS)
    stats = validate_rows(rows)
    assert stats["rows"] == 42
    assert stats["indices"] == 2
    assert stats["multi_index_securities"] == 1


def test_same_security_can_belong_to_multiple_indices():
    rows = [
        row(),
        row(snapshot_id="snap2", index_name="Nifty India Defence",
            index_type="THEMATIC"),
    ]
    assert validate_rows(rows)["multi_index_securities"] == 1


def test_duplicate_index_membership_within_snapshot_is_rejected():
    with pytest.raises(ValueError, match="duplicate"):
        validate_rows([row(), row()])


def test_unknown_snapshot_date_cannot_be_filled_implicitly():
    with pytest.raises(ValueError, match="must not claim"):
        validate_rows([row(as_of_date="2026-12-09")])


def test_invalid_isin_is_rejected():
    with pytest.raises(ValueError, match="invalid ISIN"):
        validate_rows([row(isin="NOT-AN-ISIN")])
