#!/usr/bin/env python3
"""Completed weekly/monthly 123-session RS scan entry point."""
import argparse
from pathlib import Path
import pandas as pd

try:
    from .stock_discovery import (PRICE_FILE, INDEX_FILE, CALENDAR_FILE, CLASSIFICATION_FILE,
                                  WEEKLY_OUT, MONTHLY_OUT, PERIOD_COLUMNS, calculate_period_rs,
                                  apply_verified_classification)
except ImportError:
    from stock_discovery import (PRICE_FILE, INDEX_FILE, CALENDAR_FILE, CLASSIFICATION_FILE,
                                 WEEKLY_OUT, MONTHLY_OUT, PERIOD_COLUMNS, calculate_period_rs,
                                 apply_verified_classification)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--prices", default=str(PRICE_FILE)); ap.add_argument("--indices", default=str(INDEX_FILE))
    ap.add_argument("--calendar", default=str(CALENDAR_FILE)); ap.add_argument("--weekly-out", default=str(WEEKLY_OUT))
    ap.add_argument("--monthly-out", default=str(MONTHLY_OUT)); args = ap.parse_args()
    if Path(args.prices).exists() and Path(args.indices).exists():
        prices = pd.read_parquet(args.prices); indices = pd.read_csv(args.indices)
        calendar = pd.read_csv(args.calendar) if Path(args.calendar).exists() else None
        weekly = calculate_period_rs(prices, indices, calendar, "WEEKLY")
        monthly = calculate_period_rs(prices, indices, calendar, "MONTHLY")
        mappings = pd.read_csv(CLASSIFICATION_FILE) if Path(CLASSIFICATION_FILE).exists() else None
        weekly = apply_verified_classification(weekly, mappings)
        monthly = apply_verified_classification(monthly, mappings)
    else:
        weekly = pd.DataFrame(columns=PERIOD_COLUMNS); monthly = pd.DataFrame(columns=PERIOD_COLUMNS)
        print("Weekly/monthly scans are NOT AVAILABLE: verified normalized prices are missing.")
    for path, result in ((args.weekly_out, weekly), (args.monthly_out, monthly)):
        Path(path).parent.mkdir(parents=True, exist_ok=True); result.to_csv(path, index=False)
    print(f"Completed-period rows weekly/monthly: {len(weekly)}/{len(monthly)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
