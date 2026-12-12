"""Atomic output helpers that preserve the last valid CSV on bad runs."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pandas as pd


def write_csv_atomic(frame, path, required_columns=None, key_columns=None):
    """Validate a non-empty result, serialize it, then replace the CSV atomically."""
    target = Path(path)
    required = set(frame.columns if required_columns is None else required_columns)
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"refusing output with missing columns: {sorted(missing)}")
    if frame.empty:
        raise ValueError(f"refusing to replace last-known-good output with empty data: {target}")
    if key_columns and frame.duplicated(list(key_columns), keep=False).any():
        raise ValueError(f"refusing output with duplicate keys {list(key_columns)}: {target}")

    target.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{target.stem}.", suffix=".tmp", dir=target.parent)
    os.close(descriptor)
    temp_path = Path(temporary)
    try:
        frame.to_csv(temp_path, index=False)
        reread = pd.read_csv(temp_path)
        if reread.empty or not required.issubset(reread.columns):
            raise ValueError(f"serialized output validation failed: {target}")
        if key_columns and reread.duplicated(list(key_columns), keep=False).any():
            raise ValueError(f"serialized output contains duplicate keys: {target}")
        os.replace(temp_path, target)
    finally:
        temp_path.unlink(missing_ok=True)
    return len(frame)
