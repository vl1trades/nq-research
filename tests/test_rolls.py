"""Regression tests for the roll schedule and back-adjusted continuous
series (data/processed/rolls.parquet and .../continuous_ours/).

Run with: uv run --native-tls pytest tests/test_rolls.py -v
"""

from __future__ import annotations

from pathlib import Path

import duckdb
import pandas as pd
import pytest

PROCESSED_DIR = Path(__file__).resolve().parent.parent / "data" / "processed"
ROLLS_PATH = PROCESSED_DIR / "rolls.parquet"
CONTINUOUS_OURS_GLOB = (PROCESSED_DIR / "ohlcv_1m" / "continuous_ours" / "**" / "*.parquet").as_posix()

MONTH_CODE_ORDER = {"H": 0, "M": 1, "U": 2, "Z": 3}


@pytest.fixture(scope="module")
def schedule() -> pd.DataFrame:
    return pd.read_parquet(ROLLS_PATH)


def test_rolls_are_sequential_quarterly_chain(schedule: pd.DataFrame) -> None:
    """Every roll must move to the immediately next quarterly contract
    (H->M->U->Z->H...), never skipping or reversing -- this wasn't
    enforced by the crossover algorithm, so it's a real check that the
    volume-based detection produced a sane result."""
    for _, r in schedule.iterrows():
        from_code, from_year = r["from_contract"][2], int(r["from_contract"][3:])
        to_code, to_year = r["to_contract"][2], int(r["to_contract"][3:])
        from_idx = from_year * 4 + MONTH_CODE_ORDER[from_code]
        to_idx = to_year * 4 + MONTH_CODE_ORDER[to_code]
        assert to_idx == from_idx + 1, f"non-sequential roll: {r['from_contract']} -> {r['to_contract']}"


def test_roll_count_is_plausible(schedule: pd.DataFrame) -> None:
    # ~4 quarterly rolls/year over the 16-year pull, +/- a couple for
    # partial years at each end.
    assert 60 <= len(schedule) <= 70


def test_roll_ratios_are_small(schedule: pd.DataFrame) -> None:
    """NQ's front/back basis is small (cost-of-carry, not a structural
    price gap) -- a ratio far from 1.0 would mean the roll pricing picked
    up a stale or mismatched bar rather than a fair like-for-like price."""
    assert schedule["ratio"].notna().all()
    assert (schedule["ratio"].sub(1).abs() < 0.03).all()


def test_adjusted_series_anchored_to_present() -> None:
    """Nothing should be adjusted after the most recent roll -- the last
    bar's adjusted close must equal its raw close exactly."""
    con = duckdb.connect()
    row = con.execute(
        f"""
        SELECT close, adj_close FROM read_parquet('{CONTINUOUS_OURS_GLOB}')
        ORDER BY ts_event DESC LIMIT 1
        """
    ).fetchone()
    con.close()
    assert row[0] == row[1]


def test_adjusted_series_ohlc_sanity() -> None:
    con = duckdb.connect()
    row = con.execute(
        f"""
        SELECT
          sum(CASE WHEN adj_high < greatest(adj_open, adj_close) THEN 1 ELSE 0 END),
          sum(CASE WHEN adj_low > least(adj_open, adj_close) THEN 1 ELSE 0 END),
          sum(CASE WHEN adj_close <= 0 THEN 1 ELSE 0 END)
        FROM read_parquet('{CONTINUOUS_OURS_GLOB}')
        """
    ).fetchone()
    con.close()
    assert row == (0, 0, 0)


def test_no_discontinuity_at_roll_boundaries(schedule: pd.DataFrame) -> None:
    """The whole point of back-adjustment: price should be continuous
    across every roll, not just the ones we happen to look at."""
    con = duckdb.connect()
    con.execute("SET TimeZone='UTC'")
    df = con.execute(
        f"""
        WITH ordered AS (
          SELECT ts_event, adj_close, front_contract,
                 lag(adj_close) OVER (ORDER BY ts_event) AS prev_close,
                 lag(front_contract) OVER (ORDER BY ts_event) AS prev_contract
          FROM read_parquet('{CONTINUOUS_OURS_GLOB}')
        )
        SELECT abs(adj_close / prev_close - 1) AS pct_move
        FROM ordered WHERE front_contract != prev_contract
        """
    ).df()
    con.close()
    assert len(df) == len(schedule)
    assert (df["pct_move"] < 0.005).all(), df["pct_move"].max()
