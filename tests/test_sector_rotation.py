import pandas as pd

from scripts.sector_rotation import calculate_rotation, market_regime


def sample_master(days=65):
    dates = pd.bdate_range("2026-01-01", periods=days)
    rows = []
    for i, d in enumerate(dates):
        # Benchmark rises steadily; Sector A accelerates, Sector B underperforms.
        values = {
            "Nifty 500": 1000 + i * 2,
            "Nifty IT": 500 + i * 1.8 + (i * i * 0.03),
            "Nifty Pharma": 700 + i * 0.8,
        }
        for name, close in values.items():
            category = "Broad" if name == "Nifty 500" else "Sector"
            rows.append({"DATE": d, "INDEX": name, "CATEGORY": category, "CLOSE": close})
    return pd.DataFrame(rows)


def test_rotation_has_expected_sector_rows_and_score():
    out = calculate_rotation(sample_master())
    sectors = out[out["CATEGORY"] == "Sector"]
    assert len(sectors) == 2
    assert sectors["ROTATION_SCORE"].notna().all()
    assert set(sectors["ROTATION_PHASE"]).issubset(
        {"LEADING", "IMPROVING", "WEAKENING", "LAGGING"}
    )


def test_insufficient_history_is_not_zero_or_weak():
    out = calculate_rotation(sample_master(days=4))
    sectors = out[out["CATEGORY"] == "Sector"]
    assert sectors["ROTATION_SCORE"].isna().all()
    assert (sectors["ROTATION_PHASE"] == "NOT AVAILABLE").all()


def test_market_regime_is_returned():
    out = calculate_rotation(sample_master())
    regime = market_regime(out)
    assert regime.iloc[0]["MARKET_REGIME"] in {"SUPPORTIVE", "WEAK", "MIXED / RANGE-BOUND", "NOT AVAILABLE"}

def test_thematic_indices_receive_separate_category_scores():
    master = sample_master()
    extra = master[master["INDEX"] == "Nifty IT"].copy()
    extra["INDEX"] = "Nifty Theme"
    extra["CATEGORY"] = "Thematic"
    out = calculate_rotation(pd.concat([master, extra], ignore_index=True))
    thematic = out[out["CATEGORY"] == "Thematic"]
    assert len(thematic) == 1
    assert pd.notna(thematic.iloc[0]["ROTATION_SCORE"])
    assert thematic.iloc[0]["CATEGORY_RANK"] == 1
    assert out[out["CATEGORY"] == "Sector"]["CATEGORY_RANK"].notna().all()
