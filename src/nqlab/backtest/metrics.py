"""Standard performance metrics for a trades table from engine.py.

Sharpe is computed on per-trade R-multiples, annualized assuming ~1
trade per trading day (252/year) -- each setup x anchor slice fires at
most once per session by construction, so this holds for any single
slice. It will overstate annualization if trades from multiple slices
are combined (multiple trades/day) -- aggregate to daily returns first
in that case.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

TRADING_DAYS_PER_YEAR = 252


def summarize(trades: pd.DataFrame) -> dict:
    n = len(trades)
    if n == 0:
        return {"n_trades": 0}

    wins = trades[trades["win"]]
    losses = trades[~trades["win"]]

    ordered = trades.sort_values("exit_ts")
    equity = ordered["net_usd"].cumsum()
    running_max = equity.cummax()
    drawdown = equity - running_max

    r_std = trades["r_multiple"].std()
    sharpe = (
        (trades["r_multiple"].mean() / r_std) * np.sqrt(TRADING_DAYS_PER_YEAR)
        if r_std and r_std > 0
        else float("nan")
    )

    return {
        "n_trades": n,
        "win_rate": len(wins) / n,
        "avg_win_usd": wins["net_usd"].mean() if len(wins) else 0.0,
        "avg_loss_usd": losses["net_usd"].mean() if len(losses) else 0.0,
        "expectancy_usd": trades["net_usd"].mean(),
        "expectancy_r": trades["r_multiple"].mean(),
        "total_pnl_usd": trades["net_usd"].sum(),
        "max_drawdown_usd": drawdown.min(),
        "sharpe": sharpe,
        "exit_reason_counts": trades["exit_reason"].value_counts().to_dict(),
    }


def summarize_by_period(trades: pd.DataFrame, periods: list[tuple[str, str, str]]) -> pd.DataFrame:
    """periods: list of (label, start, end) date strings."""
    rows = []
    for label, start, end in periods:
        mask = (trades["session_date"].astype(str) >= start) & (trades["session_date"].astype(str) <= end)
        s = summarize(trades[mask])
        s["period"] = label
        rows.append(s)
    df = pd.DataFrame(rows).set_index("period")
    return df[["n_trades", "win_rate", "expectancy_r", "expectancy_usd", "max_drawdown_usd", "sharpe"]]
