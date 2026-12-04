#!/usr/bin/env python3
"""Publish the EOD rotation outputs to a formatted Google Sheets dashboard.

Required environment:
  GSHEET_ID             Google spreadsheet ID
  GSHEET_CREDENTIALS    JSON service-account credentials
"""
import json
import os
from pathlib import Path

import pandas as pd
import gspread
from gspread.exceptions import WorksheetNotFound

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
ROTATION = DATA / "sector_rotation.csv"
INDEX_MASTER = DATA / "index_master.csv"

TABS = {
    "All 73 Indices": "all",
    "Sector Rotation": "sector",
    "Thematic Rotation": "thematic",
    "Market Context": "context",
    "Index History": "history",
    "Data Status": "status",
}


def clean_value(value):
    if pd.isna(value):
        return ""
    if hasattr(value, "item"):
        value = value.item()
    if isinstance(value, (pd.Timestamp,)):
        return value.strftime("%Y-%m-%d")
    return value


def dataframe_values(df):
    headers = [str(c) for c in df.columns]
    rows = [[clean_value(v) for v in row] for row in df.itertuples(index=False, name=None)]
    return [headers] + rows


def market_regime(rotation):
    match = rotation[rotation["INDEX"].astype(str).str.casefold() == "nifty 500"]
    if match.empty:
        return "NOT AVAILABLE"
    row = match.iloc[0]
    ret = pd.to_numeric(pd.Series([row.get("RETURN_20D_PCT")]), errors="coerce").iloc[0]
    trend = str(row.get("TREND_STATUS", "NOT AVAILABLE"))
    if pd.isna(ret) or trend == "NOT AVAILABLE":
        return "NOT AVAILABLE"
    if ret > 0 and trend == "ABOVE 20D SMA":
        return "SUPPORTIVE"
    if ret < 0 and trend == "BELOW 20D SMA":
        return "WEAK"
    return "MIXED / RANGE-BOUND"


def dashboard_grid(rotation, history):
    latest = str(rotation["AS_OF_DATE"].dropna().iloc[0]) if not rotation.empty else "NOT AVAILABLE"
    regime = market_regime(rotation)
    phase_counts = rotation["ROTATION_PHASE"].value_counts().to_dict()
    sector = rotation[rotation["CATEGORY"].eq("Sector")].copy()
    themes = rotation[rotation["CATEGORY"].eq("Thematic")].copy()
    for frame in (sector, themes):
        frame["ROTATION_SCORE"] = pd.to_numeric(frame["ROTATION_SCORE"], errors="coerce")
    sector = sector.sort_values("ROTATION_SCORE", ascending=False, na_position="last").head(8)
    themes = themes.sort_values("ROTATION_SCORE", ascending=False, na_position="last").head(8)
    sessions = history["DATE"].nunique() if "DATE" in history else 0
    grid = [
        ["INDIAN MARKET ROTATION SYSTEM", "", "", "", "", "", "", "", "", ""],
        [f"End-of-day dashboard | Latest available session: {latest} | 73-index universe | V1", "", "", "", "", "", "", "", "", ""],
        ["", "", "", "", "", "", "", "", "", ""],
        ["LATEST SESSION", latest, "", "MARKET REGIME", regime, "", "INDICES TRACKED", int(rotation["INDEX"].nunique()), "", "HISTORY SESSIONS", int(sessions)],
        ["", "", "", "", "", "", "", "", "", ""],
        ["ROTATION PHASE", "INDEX COUNT", "", "DATA READINESS", "STATUS", "", "MODEL NOTE", "Scores are cross-sectional within each index category; not buy/sell signals."],
        ["LEADING", int(phase_counts.get("LEADING", 0)), "", "5D / 20D", "Available when sufficient observations exist", "", "", ""],
        ["IMPROVING", int(phase_counts.get("IMPROVING", 0)), "", "60D", "NOT AVAILABLE until 61 captured sessions", "", "", ""],
        ["WEAKENING", int(phase_counts.get("WEAKENING", 0)), "", "SMA200", "NOT AVAILABLE until 200 captured sessions", "", "", ""],
        ["LAGGING", int(phase_counts.get("LAGGING", 0)), "", "Breadth", "To be expanded in next dashboard iteration", "", "", ""],
        ["", "", "", "", "", "", "", "", "", ""],
        ["TOP SECTORS BY ROTATION SCORE", "", "", "", "", "TOP THEMES BY ROTATION SCORE", "", "", "", ""],
        ["Index", "Score", "Phase", "RS 5D (pp)", "RS 20D (pp)", "Index", "Score", "Phase", "RS 5D (pp)", "RS 20D (pp)"],
    ]
    for i in range(8):
        s = sector.iloc[i] if i < len(sector) else None
        t = themes.iloc[i] if i < len(themes) else None
        def pick(row, col):
            if row is None:
                return ""
            return clean_value(row.get(col, ""))
        grid.append([
            pick(s, "INDEX"), pick(s, "ROTATION_SCORE"), pick(s, "ROTATION_PHASE"),
            pick(s, "RS_5D_PP"), pick(s, "RS_20D_PP"),
            pick(t, "INDEX"), pick(t, "ROTATION_SCORE"), pick(t, "ROTATION_PHASE"),
            pick(t, "RS_5D_PP"), pick(t, "RS_20D_PP"),
        ])
    grid += [
        ["", "", "", "", "", "", "", "", "", ""],
        ["INTERPRETATION", "LEADING = short- and medium-term RS positive | IMPROVING = short-term RS positive while medium-term RS is not yet positive.", "", "", "", "", "", "", "", ""],
        ["IMPORTANT", "This is an EOD research dashboard. Missing history is left blank / NOT AVAILABLE. Rankings are not trading recommendations.", "", "", "", "", "", "", "", ""],
    ]
    return grid


def get_or_create(spreadsheet, title, rows=100, cols=30):
    try:
        ws = spreadsheet.worksheet(title)
    except WorksheetNotFound:
        ws = spreadsheet.add_worksheet(title=title, rows=rows, cols=cols)
    return ws


def write_table(spreadsheet, title, df):
    values = dataframe_values(df)
    ws = get_or_create(spreadsheet, title, rows=max(100, len(values) + 5), cols=max(20, len(values[0]) + 2))
    ws.clear()
    ws.resize(rows=max(100, len(values) + 5), cols=max(20, len(values[0]) + 2))
    ws.update(values=values, range_name="A1", value_input_option="USER_ENTERED")
    ws.freeze(rows=1)
    ws.format("1:1", {
        "backgroundColor": {"red": 0.10, "green": 0.18, "blue": 0.30},
        "textFormat": {"foregroundColor": {"red": 1, "green": 1, "blue": 1}, "bold": True},
        "horizontalAlignment": "CENTER",
        "wrapStrategy": "WRAP",
    })
    ws.format("A:Z", {"verticalAlignment": "MIDDLE"})
    return ws


def publish():
    sheet_id = os.environ.get("GSHEET_ID", "").strip()
    credentials_json = os.environ.get("GSHEET_CREDENTIALS", "").strip()
    if not sheet_id or not credentials_json:
        raise RuntimeError("GSHEET_ID and GSHEET_CREDENTIALS GitHub secrets must both be configured.")
    if not ROTATION.exists() or not INDEX_MASTER.exists():
        raise FileNotFoundError("Expected sector_rotation.csv and index_master.csv in data/.")

    rotation = pd.read_csv(ROTATION)
    history = pd.read_csv(INDEX_MASTER)
    creds = json.loads(credentials_json)
    client = gspread.service_account_from_dict(creds)
    spreadsheet = client.open_by_key(sheet_id)

    dashboard = get_or_create(spreadsheet, "Main Dashboard", rows=40, cols=12)
    grid = dashboard_grid(rotation, history)
    dashboard.clear()
    dashboard.resize(rows=max(40, len(grid) + 2), cols=12)
    dashboard.update(values=grid, range_name="A1", value_input_option="USER_ENTERED")
    dashboard.merge_cells("A1:J1")
    dashboard.merge_cells("A2:J2")
    dashboard.merge_cells("H6:J6")
    dashboard.merge_cells("B23:J23")
    dashboard.merge_cells("B24:J24")
    dashboard.format("A1:J1", {
        "backgroundColor": {"red": 0.07, "green": 0.14, "blue": 0.25},
        "textFormat": {"foregroundColor": {"red": 1, "green": 1, "blue": 1}, "bold": True, "fontSize": 18},
        "horizontalAlignment": "CENTER",
    })
    dashboard.format("A2:J2", {
        "backgroundColor": {"red": 0.12, "green": 0.22, "blue": 0.35},
        "textFormat": {"foregroundColor": {"red": 0.88, "green": 0.93, "blue": 1}, "italic": True},
        "horizontalAlignment": "CENTER",
    })
    dashboard.format("A4:J4", {
        "backgroundColor": {"red": 0.88, "green": 0.92, "blue": 0.97},
        "textFormat": {"bold": True, "foregroundColor": {"red": 0.10, "green": 0.18, "blue": 0.30}},
        "wrapStrategy": "WRAP",
    })
    dashboard.format("A6:J6", {
        "backgroundColor": {"red": 0.10, "green": 0.18, "blue": 0.30},
        "textFormat": {"foregroundColor": {"red": 1, "green": 1, "blue": 1}, "bold": True},
        "wrapStrategy": "WRAP",
    })
    dashboard.format("A12:J13", {
        "backgroundColor": {"red": 0.10, "green": 0.18, "blue": 0.30},
        "textFormat": {"foregroundColor": {"red": 1, "green": 1, "blue": 1}, "bold": True},
        "wrapStrategy": "WRAP",
    })
    dashboard.format("A14:J21", {"wrapStrategy": "CLIP", "verticalAlignment": "MIDDLE"})
    dashboard.format("A23:J24", {
        "backgroundColor": {"red": 0.94, "green": 0.96, "blue": 0.98},
        "wrapStrategy": "WRAP",
    })
    dashboard.freeze(rows=2)
    dashboard.columns_auto_resize(0, 10)

    # Detailed tabs. Keep source history and every selected index visible.
    all_indices = rotation.sort_values(["CATEGORY", "CATEGORY_RANK"], na_position="last")
    frames = {
        "All 73 Indices": all_indices,
        "Sector Rotation": rotation[rotation["CATEGORY"].eq("Sector")].sort_values("SECTOR_RANK", na_position="last"),
        "Thematic Rotation": rotation[rotation["CATEGORY"].eq("Thematic")].sort_values("CATEGORY_RANK", na_position="last"),
        "Market Context": rotation[rotation["CATEGORY"].isin(["Broad", "Market-cap"])].sort_values(["CATEGORY", "CATEGORY_RANK"], na_position="last"),
        "Index History": history.sort_values(["DATE", "INDEX"]),
    }
    for title, frame in frames.items():
        write_table(spreadsheet, title, frame)

    status = pd.DataFrame([
        ["Latest rotation date", rotation["AS_OF_DATE"].iloc[0] if not rotation.empty else "NOT AVAILABLE"],
        ["Selected indices in latest snapshot", int(rotation["INDEX"].nunique())],
        ["Index history sessions", int(history["DATE"].nunique())],
        ["5-session RS", "Available where 6 observations exist"],
        ["20-session RS", "Available where 21 observations exist"],
        ["60-session RS", "NOT AVAILABLE until 61 observations"],
        ["SMA 20 / 50 / 200", "Calculated only when full window exists"],
        ["Market breadth", "Not yet integrated into this dashboard version"],
        ["Fundamentals", "Not yet integrated into this dashboard version"],
        ["Data policy", "Missing data is never converted to zero; source gaps remain visible in history."],
        ["Dashboard purpose", "EOD research and monitoring; not an automated buy/sell system."],
    ], columns=["DATA ITEM", "STATUS"])
    write_table(spreadsheet, "Data Status", status)
    print(f"Published dashboard: https://docs.google.com/spreadsheets/d/{sheet_id}/edit")
    print(f"Published {len(rotation)} index rows across {history['DATE'].nunique()} historical sessions.")


if __name__ == "__main__":
    publish()
