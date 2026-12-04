import pandas as pd

from scripts.publish_google_sheet import dashboard_grid, market_regime


def sample_rotation():
    return pd.DataFrame([
        {
            "AS_OF_DATE": "2026-12-04", "INDEX": "Nifty 500", "CATEGORY": "Broad",
            "RETURN_20D_PCT": 2.5, "TREND_STATUS": "ABOVE 20D SMA",
            "ROTATION_PHASE": "LEADING", "ROTATION_SCORE": 80,
            "RS_5D_PP": 1.2, "RS_20D_PP": 2.1,
        },
        {
            "AS_OF_DATE": "2026-12-04", "INDEX": "Nifty Auto", "CATEGORY": "Sector",
            "RETURN_20D_PCT": 3.0, "TREND_STATUS": "ABOVE 20D SMA",
            "ROTATION_PHASE": "IMPROVING", "ROTATION_SCORE": 90,
            "RS_5D_PP": 2.0, "RS_20D_PP": 1.0,
        },
        {
            "AS_OF_DATE": "2026-12-04", "INDEX": "Nifty IT", "CATEGORY": "Sector",
            "RETURN_20D_PCT": -1.0, "TREND_STATUS": "BELOW 20D SMA",
            "ROTATION_PHASE": "LAGGING", "ROTATION_SCORE": 20,
            "RS_5D_PP": -1.0, "RS_20D_PP": -2.0,
        },
        {
            "AS_OF_DATE": "2026-12-04", "INDEX": "Nifty EV", "CATEGORY": "Thematic",
            "RETURN_20D_PCT": 1.0, "TREND_STATUS": "ABOVE 20D SMA",
            "ROTATION_PHASE": "LEADING", "ROTATION_SCORE": 75,
            "RS_5D_PP": 0.8, "RS_20D_PP": 1.5,
        },
    ])


def test_market_regime_uses_nifty_500_context():
    assert market_regime(sample_rotation()) == "SUPPORTIVE"


def test_dashboard_grid_includes_date_and_ranked_sector():
    grid = dashboard_grid(sample_rotation(), pd.DataFrame({"DATE": ["2026-12-03", "2026-12-04"]}))
    assert grid[1][0].endswith("2026-12-04 | 73-index universe | V1")
    assert grid[13][0] == "Nifty Auto"
    assert grid[13][5] == "Nifty EV"


def test_market_regime_is_unavailable_without_benchmark():
    frame = sample_rotation()
    frame = frame[frame["INDEX"] != "Nifty 500"]
    assert market_regime(frame) == "NOT AVAILABLE"
