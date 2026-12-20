"""Attach scoring factors to a trades table: Tier 0-3, opening-range
width (a volatility proxy), and day-of-week. Reused by both the
exploratory factor analysis and the scoring model itself so they can't
drift apart.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

PROCESSED_DIR = Path(__file__).resolve().parents[3] / "data" / "processed"


def enrich_trades(trades: pd.DataFrame) -> pd.DataFrame:
    orb = pd.read_parquet(PROCESSED_DIR / "setups_orb.parquet", columns=["session_date", "anchor", "or_high", "or_low"])
    orb["or_width"] = orb["or_high"] - orb["or_low"]
    calendar = pd.read_parquet(PROCESSED_DIR / "econ_calendar.parquet", columns=["date", "tier"])

    out = trades.merge(orb[["session_date", "anchor", "or_width"]], on=["session_date", "anchor"], how="left")
    out = out.merge(calendar, left_on="session_date", right_on="date", how="left")
    out["tier"] = out["tier"].fillna(0).astype(int)
    out = out.drop(columns=["date"])
    out["dow"] = pd.to_datetime(out["session_date"]).dt.day_name()
    out["or_width_pct"] = out.groupby("anchor")["or_width"].rank(pct=True)
    return out
