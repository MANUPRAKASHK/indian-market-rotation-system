import pandas as pd
import pytest

from scripts.normalize_nse_eod import normalize_frame


def sample():
    return pd.DataFrame({
        "TradDt": ["2026-12-03"],
        "TckrSymb": ["ABC"],
        "SctySrs": ["EQ"],
        "OpnPric": [100],
        "HghPric": [110],
        "LwPric": [95],
        "ClsPric": [105],
        "TtlTradgVol": [1000],
    })


def test_normalizes_udiff_style_columns():
    result = normalize_frame(sample())
    assert result.loc[0, "symbol"] == "ABC"
    assert result.loc[0, "close"] == 105
    assert result.loc[0, "validation_status"] == "VALID"


def test_invalid_ohlc_is_flagged_not_repaired():
    frame = sample()
    frame.loc[0, "HghPric"] = 90
    result = normalize_frame(frame)
    assert result.loc[0, "validation_status"] == "REVIEW"


def test_missing_required_column_fails_loudly():
    frame = sample().drop(columns=["ClsPric"])
    with pytest.raises(ValueError, match="Missing required fields"):
        normalize_frame(frame)
