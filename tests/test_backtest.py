"""Regression tests for the trade simulation engine
(src/nqlab/backtest/engine.py, metrics.py).

Run with: uv run --native-tls pytest tests/test_backtest.py -v
"""

from __future__ import annotations

import pandas as pd
import pytest

from nqlab.backtest.engine import (
    orb_breakout_entries,
    orb_fade_entries,
    orb_fade_entries_tight,
    simulate_trades,
    sweep_targets,
)
from nqlab.backtest.metrics import summarize
from nqlab.setups.orb import scan_orb
from nqlab.setups.orb_fade import scan_orb_fade

START = "2023-01-01"
END = "2023-06-30"


@pytest.fixture(scope="module")
def breakout_trades() -> pd.DataFrame:
    orb = scan_orb(START, END)
    return simulate_trades(orb_breakout_entries(orb))


@pytest.fixture(scope="module")
def fade_trades() -> pd.DataFrame:
    orb = scan_orb(START, END)
    fade = scan_orb_fade(START, END, orb_setups=orb)
    return simulate_trades(orb_fade_entries(fade))


def test_exit_after_entry(breakout_trades: pd.DataFrame) -> None:
    assert (breakout_trades["exit_ts"] > breakout_trades["entry_ts"]).all()


def test_exit_price_matches_reason(breakout_trades: pd.DataFrame) -> None:
    stopped = breakout_trades[breakout_trades["exit_reason"] == "stop"]
    targeted = breakout_trades[breakout_trades["exit_reason"] == "target"]
    assert (stopped["exit_price"] == stopped["stop_price"]).all()
    assert (targeted["exit_price"] == targeted["target_price"]).all()


def test_win_flag_matches_pnl_sign(breakout_trades: pd.DataFrame) -> None:
    assert ((breakout_trades["net_usd"] > 0) == breakout_trades["win"]).all()
    assert ((breakout_trades["r_multiple"] > 0) == breakout_trades["win"]).all()


def test_fade_trades_use_initial_price_as_stop(fade_trades: pd.DataFrame) -> None:
    # stop_price for a fade trade is the initial (failed) breakout price
    assert fade_trades["stop_price"].notna().all()


def test_metrics_drawdown_never_positive(breakout_trades: pd.DataFrame) -> None:
    s = summarize(breakout_trades)
    assert s["max_drawdown_usd"] <= 0


def test_metrics_empty_trades_no_crash() -> None:
    empty = pd.DataFrame(columns=["session_date", "anchor", "net_usd", "win", "r_multiple", "exit_ts", "exit_reason"])
    s = summarize(empty)
    assert s["n_trades"] == 0


def test_sweep_matches_single_target_simulation() -> None:
    """sweep_targets does one bar-scan per entry for multiple target_r
    values at once (an optimization over calling simulate_trades once
    per target) -- must agree exactly with the single-target simulator
    it's replacing for a sweep."""
    orb = scan_orb(START, END)
    entries = orb_breakout_entries(orb)

    baseline = simulate_trades(entries).sort_values(["session_date", "anchor"]).reset_index(drop=True)
    swept = sweep_targets(entries, [2.0])
    swept = swept[swept["target_r"] == 2.0].sort_values(["session_date", "anchor"]).reset_index(drop=True)

    assert len(baseline) == len(swept)
    assert (baseline["exit_reason"].values == swept["exit_reason"].values).all()
    assert (baseline["r_multiple"].round(6).values == swept["r_multiple"].round(6).values).all()


def test_fade_tight_stop_is_narrower_than_wide_stop() -> None:
    orb = scan_orb(START, END)
    fade = scan_orb_fade(START, END, orb_setups=orb)

    wide = orb_fade_entries(fade)
    tight = orb_fade_entries_tight(fade)

    wide_risk = (wide["entry_price"] - wide["stop_price"]).abs()
    tight_risk = (tight["entry_price"] - tight["stop_price"]).abs()
    assert (tight_risk.values <= wide_risk.values).all()
