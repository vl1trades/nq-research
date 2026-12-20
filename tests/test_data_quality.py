"""Data quality regression tests for the processed OHLCV-1m Parquet.

Run with: uv run --native-tls pytest tests/test_data_quality.py -v

These guard against silent regressions in the raw data or the conversion
pipeline -- if a future re-pull introduces a new gap or an OHLC violation,
these should fail instead of it being discovered inside a backtest.
"""

from __future__ import annotations

import pandas as pd
import pytest

from nqlab.data.quality import (
    CONTINUOUS_GLOB,
    KNOWN_HOLIDAY_ZERO_SESSIONS,
    KNOWN_MISSING_SESSIONS,
    KNOWN_THIN_SESSIONS,
    OUTRIGHT_GLOB,
    contract_expiration_dates,
    ohlc_sanity_violations,
    session_bar_counts,
)

PULL_START = "2010-06-06"
PULL_END = "2026-08-06"


@pytest.mark.parametrize("glob", [CONTINUOUS_GLOB, OUTRIGHT_GLOB])
def test_ohlc_sanity(glob: str) -> None:
    violations = ohlc_sanity_violations(glob)
    assert all(v == 0 for v in violations.values()), violations


def test_no_unexpected_missing_sessions() -> None:
    """Every zero-bar session must be a known holiday closure or one of
    the confirmed vendor outages in KNOWN_MISSING_SESSIONS. Anything else
    is a new, uninvestigated gap."""
    df = session_bar_counts(PULL_START, PULL_END)
    zero_bar = df[df["bar_count"] == 0].copy()
    zero_bar["session_label"] = zero_bar["market_close"].dt.strftime("%Y-%m-%d")

    known = KNOWN_MISSING_SESSIONS | KNOWN_HOLIDAY_ZERO_SESSIONS
    unexplained = zero_bar[~zero_bar["session_label"].isin(known)]
    assert unexplained.empty, (
        f"New unexplained zero-bar sessions found: {unexplained['session_label'].tolist()}"
    )


def test_no_unexpected_thin_sessions() -> None:
    """Flag sessions well below a normal bar count that aren't a known
    Sunday reopen (naturally thin), within a day of a contract expiration
    (NQ halts its normal session on expiration day -- expected), or
    already in KNOWN_THIN_SESSIONS."""
    df = session_bar_counts(PULL_START, PULL_END)
    df["session_label"] = df["market_close"].dt.strftime("%Y-%m-%d")
    df["is_sunday_reopen"] = df["market_open"].dt.dayofweek == 6

    expirations = contract_expiration_dates()
    session_date = df["market_close"].dt.normalize()
    # Catches both expiration day itself and the day immediately before it
    # (session_date + 1 == expiration means session_date is the day before).
    near_expiration = (
        session_date.dt.strftime("%Y-%m-%d").isin(expirations)
        | (session_date + pd.Timedelta(days=1)).dt.strftime("%Y-%m-%d").isin(expirations)
    )
    # The final session in the pull is necessarily partial -- the download
    # simply stopped partway through the current trading day.
    is_last_session = df["market_close"] == df["market_close"].max()

    normal = df[
        (df["bar_count"] > 1200) & ~df["is_sunday_reopen"] & ~near_expiration & ~is_last_session
    ]
    baseline = normal["bar_count"].median()

    thin = df[
        (df["bar_count"] > 0)
        & (df["bar_count"] < 0.5 * baseline)
        & ~df["is_sunday_reopen"]
        & ~near_expiration
        & ~is_last_session
    ]
    unexplained = thin[~thin["session_label"].isin(KNOWN_THIN_SESSIONS | KNOWN_MISSING_SESSIONS)]
    assert unexplained.empty, (
        f"New unexplained thin sessions found: {unexplained['session_label'].tolist()}"
    )
