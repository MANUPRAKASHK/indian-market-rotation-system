#!/usr/bin/env python3
"""Phase 3 technical discovery: transparent daily breakout and weekly EMA20 scans.

Input files are Phase 2 daily_ohlcv.csv.gz and weekly_ohlcv.csv.gz.
Signals are provisional until corporate-action adjustment status is verified.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DAILY = ROOT / "data/phase2_history/daily_ohlcv.csv.gz"
DEFAULT_WEEKLY = ROOT / "data/phase2_history/weekly_ohlcv.csv.gz"
DEFAULT_OUT = ROOT / "data/phase3_technical"


def _validate(frame: pd.DataFrame, weekly: bool = False) -> pd.DataFrame:
    date_col = "WEEK_END" if weekly else "DATE"
    required = {date_col, "SYMBOL", "SERIES", "ISIN", "OPEN", "HIGH", "LOW", "CLOSE", "VOLUME"}
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"History missing columns: {sorted(missing)}")
    d = frame.copy()
    d[date_col] = pd.to_datetime(d[date_col], errors="coerce")
    for c in ("SYMBOL", "SERIES", "ISIN"):
        d[c] = d[c].fillna("").astype(str).str.strip()
    for c in ("OPEN", "HIGH", "LOW", "CLOSE", "VOLUME"):
        d[c] = pd.to_numeric(d[c], errors="coerce")
    d = d[d[date_col].notna() & d["SERIES"].isin(["EQ"]) & d["CLOSE"].gt(0)]
    key = [date_col, "SYMBOL", "SERIES"]
    if d.duplicated(key).any():
        raise ValueError(f"Duplicate security/date rows: {key}")
    invalid = (d["HIGH"] < d["LOW"]) | (d["HIGH"] < d[["OPEN", "CLOSE"]].max(axis=1)) | (d["LOW"] > d[["OPEN", "CLOSE"]].min(axis=1))
    if invalid.fillna(False).any():
        raise ValueError("Invalid OHLC relationships")
    return d.sort_values(["ISIN", "SYMBOL", date_col]).reset_index(drop=True)


def build_daily_indicators(daily: pd.DataFrame) -> pd.DataFrame:
    d = _validate(daily, weekly=False)
    rows = []
    for (isin, symbol, series), g in d.groupby(["ISIN", "SYMBOL", "SERIES"], dropna=False, sort=True):
        g = g.sort_values("DATE").reset_index(drop=True)
        close, high, low, volume = g["CLOSE"], g["HIGH"], g["LOW"], g["VOLUME"]
        prev_close = close.shift(1)
        tr = pd.concat([high - low, (high - prev_close).abs(), (low - prev_close).abs()], axis=1).max(axis=1)
        ema = {n: close.ewm(span=n, adjust=False, min_periods=n).mean() for n in (20, 50, 200)}
        avg_vol20 = volume.rolling(20, min_periods=20).mean()
        prior_high252 = high.rolling(252, min_periods=252).max().shift(1)
        for i in range(len(g)):
            row = {
                "AS_OF_DATE": g.loc[i, "DATE"].date().isoformat(), "ISIN": isin,
                "SYMBOL": symbol, "SERIES": series, "CLOSE": close.iloc[i],
                "VOLUME": volume.iloc[i], "HISTORY_SESSIONS": i + 1,
                "EMA20": ema[20].iloc[i], "EMA50": ema[50].iloc[i], "EMA200": ema[200].iloc[i],
                "ATR14": tr.rolling(14, min_periods=14).mean().iloc[i],
                "AVG_VOLUME_20D": avg_vol20.iloc[i],
                "REL_VOLUME_20D": volume.iloc[i] / avg_vol20.iloc[i] if pd.notna(avg_vol20.iloc[i]) and avg_vol20.iloc[i] > 0 else pd.NA,
                "PRIOR_252D_HIGH": prior_high252.iloc[i],
                "DISTANCE_TO_252D_HIGH_PCT": (close.iloc[i] / prior_high252.iloc[i] - 1) * 100 if pd.notna(prior_high252.iloc[i]) and prior_high252.iloc[i] > 0 else pd.NA,
                "RETURN_20D_PCT": (close.iloc[i] / close.iloc[i-20] - 1) * 100 if i >= 20 and close.iloc[i-20] > 0 else pd.NA,
                "RETURN_60D_PCT": (close.iloc[i] / close.iloc[i-60] - 1) * 100 if i >= 60 and close.iloc[i-60] > 0 else pd.NA,
                "PRICE_ADJUSTMENT_STATUS": "UNVERIFIED_RAW_PRICES",
            }
            row["ATR14_PCT"] = row["ATR14"] / row["CLOSE"] * 100 if pd.notna(row["ATR14"]) else pd.NA
            ma_values = [ema[n].iloc[i] for n in (20, 50, 200)]
            valid_ma = [v for v in ma_values if pd.notna(v) and v > 0]
            row["MA_COMPRESSION_WIDTH_PCT"] = ((max(valid_ma) / min(valid_ma) - 1) * 100) if len(valid_ma) == 3 else pd.NA
            row["MA_COMPRESSED_WITHIN_3PCT"] = bool(pd.notna(row["MA_COMPRESSION_WIDTH_PCT"]) and row["MA_COMPRESSION_WIDTH_PCT"] <= 3.0)
            row["NEW_252D_CLOSING_HIGH"] = bool(pd.notna(row["PRIOR_252D_HIGH"]) and close.iloc[i] > row["PRIOR_252D_HIGH"])
            row["NEAR_252D_HIGH_3PCT"] = bool(pd.notna(row["DISTANCE_TO_252D_HIGH_PCT"]) and -3 <= row["DISTANCE_TO_252D_HIGH_PCT"] <= 0)
            rows.append(row)
    return pd.DataFrame(rows)


def build_weekly_ema20_scan(weekly: pd.DataFrame, proximity_pct: float = 3.0) -> pd.DataFrame:
    d = _validate(weekly, weekly=True)
    rows = []
    for (isin, symbol, series), g in d.groupby(["ISIN", "SYMBOL", "SERIES"], dropna=False, sort=True):
        g = g.sort_values("WEEK_END").reset_index(drop=True)
        ema20 = g["CLOSE"].ewm(span=20, adjust=False, min_periods=20).mean()
        for i in range(len(g)):
            e = ema20.iloc[i]
            if pd.isna(e) or e <= 0:
                continue
            close, high, low = g.loc[i, ["CLOSE", "HIGH", "LOW"]]
            dist = (close / e - 1) * 100
            slope = (e / ema20.iloc[i-4] - 1) * 100 if i >= 4 and pd.notna(ema20.iloc[i-4]) and ema20.iloc[i-4] > 0 else pd.NA
            rows.append({
                "AS_OF_WEEK": g.loc[i, "WEEK_END"].date().isoformat(), "ISIN": isin,
                "SYMBOL": symbol, "SERIES": series, "WEEK_CLOSE": close,
                "WEEK_HIGH": high, "WEEK_LOW": low, "WEEKLY_EMA20": e,
                "DISTANCE_TO_WEEKLY_EMA20_PCT": dist,
                "EMA20_SLOPE_4W_PCT": slope,
                "WICK_TOUCHED_EMA20": bool(low <= e <= high),
                "CLOSE_WITHIN_EMA20_BAND": bool(abs(dist) <= proximity_pct),
                "WEEKLY_EMA20_PULLBACK_CANDIDATE": bool((low <= e <= high) or abs(dist) <= proximity_pct),
                "PRICE_ADJUSTMENT_STATUS": "UNVERIFIED_RAW_PRICES",
            })
    return pd.DataFrame(rows)



def build_weekly_base_candidates(
    weekly: pd.DataFrame,
    windows: tuple[int, ...] = (26, 52, 78, 104),
    max_close_zone_width_pct: float = 30.0,
) -> pd.DataFrame:
    """Measure multi-horizon bases using closes for the zone and wicks for extremes.

    This is a broad base/contraction candidate screen, not a visual pattern label.
    It intentionally retains 2+ year flat bases when 104 weekly bars exist.
    """
    d = _validate(weekly, weekly=True)
    rows = []
    for (isin, symbol, series), g in d.groupby(["ISIN", "SYMBOL", "SERIES"], dropna=False, sort=True):
        g = g.sort_values("WEEK_END").reset_index(drop=True)
        for window in windows:
            if len(g) < window:
                continue
            x = g.tail(window).reset_index(drop=True)
            close = x["CLOSE"]
            high = x["HIGH"]
            low = x["LOW"]
            volume = x["VOLUME"]
            mid = float(close.median())
            if mid <= 0:
                continue
            close_width = (float(close.max()) - float(close.min())) / mid * 100
            full_range = (float(high.max()) - float(low.min())) / mid * 100
            drawdown = (float(close.max()) - float(close.min())) / float(close.max()) * 100
            half = window // 2
            first, second = x.iloc[:half], x.iloc[-half:]
            first_tr = (first["HIGH"] - first["LOW"]).mean()
            second_tr = (second["HIGH"] - second["LOW"]).mean()
            range_contraction = (second_tr / first_tr) if pd.notna(first_tr) and first_tr > 0 else pd.NA
            first_vol, second_vol = first["VOLUME"].mean(), second["VOLUME"].mean()
            volume_contraction = (second_vol / first_vol) if pd.notna(first_vol) and first_vol > 0 else pd.NA
            higher_low = float(second["LOW"].min()) >= float(first["LOW"].min())
            candidate = close_width <= max_close_zone_width_pct
            rows.append({
                "AS_OF_WEEK": x.iloc[-1]["WEEK_END"].date().isoformat(),
                "ISIN": isin, "SYMBOL": symbol, "SERIES": series,
                "WINDOW_WEEKS": window, "BASE_DURATION_WEEKS": window,
                "CLOSE_ZONE_WIDTH_PCT": close_width,
                "FULL_WICK_RANGE_WIDTH_PCT": full_range,
                "CLOSE_DRAWDOWN_PCT": drawdown,
                "RANGE_CONTRACTION_RATIO": range_contraction,
                "VOLUME_CONTRACTION_RATIO": volume_contraction,
                "HIGHER_LOW_STRUCTURE": higher_low,
                "BASE_CANDIDATE": bool(candidate),
                "BASIC_CONTRACTION_CANDIDATE": bool(
                    candidate and pd.notna(range_contraction) and range_contraction < 1.0
                    and higher_low
                ),
                "PRICE_ADJUSTMENT_STATUS": "UNVERIFIED_RAW_PRICES",
                "CANDIDATE_NOTE": "Close-defined base zone; wick extremes and contraction reported separately",
            })
    return pd.DataFrame(rows)



def build_weekly_pattern_candidates(weekly: pd.DataFrame) -> pd.DataFrame:
    """Emit transparent latest-bar VCP, flag and cup-with-handle heuristics.

    These are deliberately broad algorithmic candidates, not visual chart-pattern
    confirmations. Every calculation uses only the supplied completed weekly bars.
    """
    d = _validate(weekly, weekly=True)
    rows = []
    for (isin, symbol, series), g in d.groupby(["ISIN", "SYMBOL", "SERIES"], dropna=False, sort=True):
        g = g.sort_values("WEEK_END").reset_index(drop=True)
        if g.empty:
            continue
        row = {
            "AS_OF_WEEK": g.iloc[-1]["WEEK_END"].date().isoformat(),
            "ISIN": isin, "SYMBOL": symbol, "SERIES": series,
            "VCP_CANDIDATE": False, "FLAG_CANDIDATE": False,
            "CUP_HANDLE_CANDIDATE": False,
            "VCP_RANGE_1_PCT": pd.NA, "VCP_RANGE_2_PCT": pd.NA,
            "VCP_RANGE_3_PCT": pd.NA, "VCP_VOLUME_RATIO_3_TO_1": pd.NA,
            "FLAG_PRIOR_ADVANCE_PCT": pd.NA, "FLAG_PULLBACK_PCT": pd.NA,
            "FLAG_RANGE_WIDTH_PCT": pd.NA, "FLAG_VOLUME_RATIO": pd.NA,
            "CUP_DEPTH_PCT": pd.NA, "CUP_RIGHT_RIM_GAP_PCT": pd.NA,
            "HANDLE_PULLBACK_PCT": pd.NA, "HANDLE_VOLUME_RATIO": pd.NA,
            "PRICE_ADJUSTMENT_STATUS": "UNVERIFIED_RAW_PRICES",
        }
        # Three successive 4-week contractions: narrowing ranges, lower lows
        # avoided, and declining volume. This is a broad VCP-style proxy.
        if len(g) >= 12:
            x = g.tail(12).reset_index(drop=True)
            segments = [x.iloc[i:i+4] for i in (0, 4, 8)]
            ranges = [
                (float(s["HIGH"].max()) - float(s["LOW"].min()))
                / max(float(s["CLOSE"].median()), 1e-9) * 100
                for s in segments
            ]
            vols = [float(s["VOLUME"].mean()) for s in segments]
            lows = [float(s["LOW"].min()) for s in segments]
            row.update({
                "VCP_RANGE_1_PCT": ranges[0], "VCP_RANGE_2_PCT": ranges[1],
                "VCP_RANGE_3_PCT": ranges[2],
                "VCP_VOLUME_RATIO_3_TO_1": vols[2] / vols[0] if vols[0] > 0 else pd.NA,
                "VCP_CANDIDATE": bool(
                    ranges[0] > ranges[1] > ranges[2]
                    and ranges[2] <= 20.0
                    and lows[2] >= lows[0]
                    and vols[0] > 0 and vols[2] < vols[0]
                ),
            })

        # 12-week impulse followed by a 6-week compact flag/pennant-like pause.
        if len(g) >= 18:
            x = g.tail(18).reset_index(drop=True)
            impulse, flag = x.iloc[:12], x.iloc[12:]
            start_close = float(impulse.iloc[0]["CLOSE"])
            impulse_peak = float(impulse["HIGH"].max())
            flag_low, flag_high = float(flag["LOW"].min()), float(flag["HIGH"].max())
            advance = (impulse_peak / start_close - 1) * 100 if start_close > 0 else pd.NA
            pullback = (impulse_peak - flag_low) / impulse_peak * 100 if impulse_peak > 0 else pd.NA
            width = (flag_high - flag_low) / max(float(flag["CLOSE"].median()), 1e-9) * 100
            first_vol, flag_vol = float(impulse["VOLUME"].mean()), float(flag["VOLUME"].mean())
            vol_ratio = flag_vol / first_vol if first_vol > 0 else pd.NA
            row.update({
                "FLAG_PRIOR_ADVANCE_PCT": advance, "FLAG_PULLBACK_PCT": pullback,
                "FLAG_RANGE_WIDTH_PCT": width, "FLAG_VOLUME_RATIO": vol_ratio,
                "FLAG_CANDIDATE": bool(
                    pd.notna(advance) and advance >= 25.0
                    and pd.notna(pullback) and pullback <= 25.0
                    and width <= 20.0 and pd.notna(vol_ratio) and vol_ratio < 0.9
                    and float(flag.iloc[-1]["CLOSE"]) >= start_close
                ),
            })

        # 40-week cup proxy: left rim, 24-week rounded cup, right-side recovery,
        # then a 4-week handle. It is a numerical candidate only.
        if len(g) >= 40:
            x = g.tail(40).reset_index(drop=True)
            left_rim = float(x.iloc[:8]["HIGH"].max())
            cup_body = x.iloc[8:32]
            cup_low = float(cup_body["LOW"].min())
            right_side = x.iloc[32:36]
            right_rim = float(right_side["HIGH"].max())
            handle = x.iloc[36:40]
            cup_depth = (left_rim - cup_low) / left_rim * 100 if left_rim > 0 else pd.NA
            rim_gap = abs(right_rim / left_rim - 1) * 100 if left_rim > 0 else pd.NA
            handle_low = float(handle["LOW"].min())
            handle_pullback = (right_rim - handle_low) / right_rim * 100 if right_rim > 0 else pd.NA
            prior_vol = float(x.iloc[:36]["VOLUME"].mean())
            handle_vol = float(handle["VOLUME"].mean())
            handle_ratio = handle_vol / prior_vol if prior_vol > 0 else pd.NA
            row.update({
                "CUP_DEPTH_PCT": cup_depth, "CUP_RIGHT_RIM_GAP_PCT": rim_gap,
                "HANDLE_PULLBACK_PCT": handle_pullback, "HANDLE_VOLUME_RATIO": handle_ratio,
                "CUP_HANDLE_CANDIDATE": bool(
                    pd.notna(cup_depth) and 12.0 <= cup_depth <= 35.0
                    and pd.notna(rim_gap) and rim_gap <= 10.0
                    and pd.notna(handle_pullback) and 0 <= handle_pullback <= 15.0
                    and pd.notna(handle_ratio) and handle_ratio < 1.0
                    and float(handle.iloc[-1]["CLOSE"]) >= right_rim * 0.85
                ),
            })
        rows.append(row)
    return pd.DataFrame(rows)


def run(daily_path: Path, weekly_path: Path, out_dir: Path):
    daily = pd.read_csv(daily_path)
    weekly = pd.read_csv(weekly_path)
    indicators = build_daily_indicators(daily)
    ema_scan = build_weekly_ema20_scan(weekly)
    base_scan = build_weekly_base_candidates(weekly)
    pattern_scan = build_weekly_pattern_candidates(weekly)
    out_dir.mkdir(parents=True, exist_ok=True)
    indicators.to_csv(out_dir / "daily_technical_indicators.csv.gz", index=False, compression="gzip")
    latest = indicators.sort_values("AS_OF_DATE").groupby(["ISIN", "SYMBOL", "SERIES"], dropna=False).tail(1)
    latest.to_csv(out_dir / "breakout_proximity_candidates.csv", index=False)
    if not ema_scan.empty:
        latest_week = ema_scan["AS_OF_WEEK"].max()
        ema_scan = ema_scan[ema_scan["AS_OF_WEEK"].eq(latest_week)]
    ema_scan.to_csv(out_dir / "weekly_ema20_candidates.csv", index=False)
    base_scan.to_csv(out_dir / "weekly_base_candidates.csv", index=False)
    pattern_scan.to_csv(out_dir / "weekly_pattern_candidates.csv", index=False)
    if not base_scan.empty:
        latest_base_week = base_scan["AS_OF_WEEK"].max()
        base_scan = base_scan[base_scan["AS_OF_WEEK"].eq(latest_base_week)]
        base_scan.to_csv(out_dir / "latest_weekly_base_candidates.csv", index=False)
    print({"indicator_rows": len(indicators), "latest_securities": len(latest),
           "weekly_ema20_rows": len(ema_scan), "weekly_base_rows": len(base_scan),
           "weekly_pattern_rows": len(pattern_scan),
           "vcp_candidates": int(pattern_scan["VCP_CANDIDATE"].sum()) if not pattern_scan.empty else 0,
           "flag_candidates": int(pattern_scan["FLAG_CANDIDATE"].sum()) if not pattern_scan.empty else 0,
           "cup_handle_candidates": int(pattern_scan["CUP_HANDLE_CANDIDATE"].sum()) if not pattern_scan.empty else 0,
           "as_of_date": indicators["AS_OF_DATE"].max() if not indicators.empty else None})
    return indicators, latest, ema_scan, base_scan, pattern_scan


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--daily", type=Path, default=DEFAULT_DAILY)
    ap.add_argument("--weekly", type=Path, default=DEFAULT_WEEKLY)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args()
    run(args.daily, args.weekly, args.out)


if __name__ == "__main__":
    main()
