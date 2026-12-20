"""Regression tests for the ORB setup scanner (src/nqlab/setups/orb.py).

Run with: uv run --native-tls pytest tests/test_setups_orb.py -v
"""

from __future__ import annotations

import pandas as pd
import pytest

from nqlab.setups.orb import scan_orb

START = "2023-01-01"
END = "2023-12-31"


@pytest.fixture(scope="module")
def setups() -> pd.DataFrame:
    return scan_orb(START, END)


def test_both_anchors_present_and_balanced(setups: pd.DataFrame) -> None:
    counts = setups["anchor"].value_counts()
    assert set(counts.index) == {"macro", "cash"}
    assert abs(counts["macro"] - counts["cash"]) <= 2


def test_or_high_above_or_low(setups: pd.DataFrame) -> None:
    assert (setups["or_high"] > setups["or_low"]).all()


def test_breakout_after_or_window(setups: pd.DataFrame) -> None:
    fired = setups.dropna(subset=["breakout_ts"])
    assert (fired["breakout_ts"] >= fired["or_end"]).all()


def test_breakout_price_consistent_with_direction(setups: pd.DataFrame) -> None:
    fired = setups.dropna(subset=["breakout_ts"])
    longs = fired[fired["breakout_direction"] == "long"]
    shorts = fired[fired["breakout_direction"] == "short"]
    assert (longs["breakout_price"] > longs["or_high"]).all()
    assert (shorts["breakout_price"] < shorts["or_low"]).all()


def test_direction_not_skewed(setups: pd.DataFrame) -> None:
    """A symmetric breakout rule shouldn't have a strong long/short bias
    -- a big skew would suggest a bug (e.g. checking one side first and
    never reaching the other)."""
    fired = setups.dropna(subset=["breakout_direction"])
    long_frac = (fired["breakout_direction"] == "long").mean()
    assert 0.35 < long_frac < 0.65


def test_dst_shifts_anchor_utc_hour() -> None:
    """Same check as check_sessions.py, applied to the ORB windows: a
    winter and summer session must resolve to a different UTC hour for
    the same 08:30/09:30 ET anchor."""
    df = scan_orb("2023-01-03", "2023-01-05")
    winter_cash = df[df["anchor"] == "cash"].iloc[0]["or_start"]
    df2 = scan_orb("2023-07-03", "2023-07-05")
    summer_cash = df2[df2["anchor"] == "cash"].iloc[0]["or_start"]
    assert winter_cash.hour != summer_cash.hour
