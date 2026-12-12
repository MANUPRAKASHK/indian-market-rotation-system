#!/usr/bin/env python3
"""Daily stock RS calculation entry point, kept separate from period scans."""
import argparse
from pathlib import Path
import pandas as pd

try:
    from .stock_discovery import (PRICE_FILE, INDEX_FILE, DAILY_OUT, DAILY_COLUMNS, CLASSIFICATION_FILE,
                                  calculate_daily_rs, apply_verified_classification)
except ImportError:
    from stock_discovery import (PRICE_FILE, INDEX_FILE, DAILY_OUT, DAILY_COLUMNS, CLASSIFICATION_FILE,
                                 calculate_daily_rs, apply_verified_classification)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--prices", default=str(PRICE_FILE)); ap.add_argument("--indices", default=str(INDEX_FILE))
    ap.add_argument("--out", default=str(DAILY_OUT)); args = ap.parse_args()
    if not Path(args.prices).exists() or not Path(args.indices).exists():
        result = pd.DataFrame(columns=DAILY_COLUMNS)
        print("Daily stock RS is NOT AVAILABLE: verified normalized prices are missing.")
    else:
        result = calculate_daily_rs(pd.read_parquet(args.prices), pd.read_csv(args.indices))
        mappings = pd.read_csv(CLASSIFICATION_FILE) if Path(CLASSIFICATION_FILE).exists() else None
        result = apply_verified_classification(result, mappings)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True); result.to_csv(args.out, index=False)
    print(f"Daily stock RS rows: {len(result)}; output: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
