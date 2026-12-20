"""Lightweight trade simulation for setup instances (ORB breakout, ORB
fade). A custom event-driven scan, not vectorbt -- each setup instance
already has a well-defined entry bar, so simulating the exit is the same
"scan forward for a price level" pattern already used in orb.py /
orb_fade.py, and pulling in a separate backtesting library would be more
machinery than the problem needs.

Trade management rule (see CLAUDE.md conversation for full reasoning --
these are defaults, not fit to the data, and are meant to be revisited):
- Stop and target are defined per setup type in the adapter functions
  below (orb_breakout_entries / orb_fade_entries), since "what
  invalidates the idea" differs between a breakout and a fade.
- Target = 2x the stop distance (2R), a simple starting convention.
- Time-stop = 16:00 ET, same cutoff already used for detection. If
  neither stop nor target is touched by then, exit at the last bar's
  close.
- If a single bar touches both stop and target (can't be resolved
  without tick data), the stop is assumed to have been hit first --
  the conservative assumption.

Costs (NQ: $20/point, $5/tick):
- SLIPPAGE_PTS = 0.25 (1 tick) applied against the trade on both entry
  and exit.
- COMMISSION_PER_SIDE_USD = $2.50 -- a round, conservative retail-futures
  placeholder. Adjust to your actual broker's rate.
"""

from __future__ import annotations

from datetime import time

import pandas as pd

from nqlab.config import SessionConfig
from nqlab.setups.orb import SESSIONS_YAML, load_price_data

POINT_VALUE_USD = 20.0
SLIPPAGE_PTS = 0.25
COMMISSION_PER_SIDE_USD = 2.50
TARGET_R = 2.0
TIME_STOP_LOCAL = time(16, 0)


def orb_breakout_entries(orb_setups: pd.DataFrame) -> pd.DataFrame:
    """Trade IN the breakout direction. Stop = opposite OR level."""
    df = orb_setups.dropna(subset=["breakout_ts"]).copy()
    df["direction"] = df["breakout_direction"]
    df["entry_ts"] = df["breakout_ts"]
    df["entry_price"] = df["breakout_price"]
    df["stop_price"] = df["or_low"].where(df["direction"] == "long", df["or_high"])
    df["setup"] = "orb_breakout"
    return df[["session_date", "anchor", "setup", "direction", "entry_ts", "entry_price", "stop_price", "front_contract"]]


def orb_fade_entries(orb_fade_setups: pd.DataFrame) -> pd.DataFrame:
    """Trade IN the fade direction. Stop = the initial breakout's own
    price -- if price re-exceeds that, the fade thesis is invalidated."""
    df = orb_fade_setups.dropna(subset=["fade_ts"]).copy()
    df["direction"] = df["fade_direction"]
    df["entry_ts"] = df["fade_ts"]
    df["entry_price"] = df["fade_price"]
    df["stop_price"] = df["initial_price"]
    df["setup"] = "orb_fade"
    return df[["session_date", "anchor", "setup", "direction", "entry_ts", "entry_price", "stop_price", "front_contract"]]


def orb_fade_entries_tight(orb_fade_setups: pd.DataFrame) -> pd.DataFrame:
    """Alternate fade stop: OR width measured from the fade entry itself,
    not all the way back to the initial breakout's peak. Much tighter
    than orb_fade_entries's stop (which includes the full OR width plus
    however far the original breakout overshot before failing)."""
    df = orb_fade_setups.dropna(subset=["fade_ts"]).copy()
    df["direction"] = df["fade_direction"]
    df["entry_ts"] = df["fade_ts"]
    df["entry_price"] = df["fade_price"]
    or_width = df["or_high"] - df["or_low"]
    df["stop_price"] = df["entry_price"] + or_width.where(df["direction"] == "short", -or_width)
    df["setup"] = "orb_fade_tight"
    return df[["session_date", "anchor", "setup", "direction", "entry_ts", "entry_price", "stop_price", "front_contract"]]


def _simulate_one(day_bars: pd.DataFrame, entry_ts, stop_price, target_price, direction: str, time_stop):
    """day_bars is the full session's bars (not pre-sliced to after-entry)
    so the time-stop fallback always has a valid bar to exit on, even if
    entry happens in the last minute before the cutoff."""
    window = day_bars.loc[entry_ts + pd.Timedelta(minutes=1) : time_stop - pd.Timedelta(microseconds=1)]
    for ts, bar in window.iterrows():
        hit_stop = bar["low"] <= stop_price if direction == "long" else bar["high"] >= stop_price
        hit_target = bar["high"] >= target_price if direction == "long" else bar["low"] <= target_price
        if hit_stop:
            return ts, stop_price, "stop"
        if hit_target:
            return ts, target_price, "target"
    last = day_bars.loc[: time_stop - pd.Timedelta(microseconds=1)].iloc[-1]
    return last.name, last["close"], "time"


def _cost_adjust(entry_price, exit_price, sign, risk):
    fill_entry = entry_price + sign * SLIPPAGE_PTS
    fill_exit = exit_price - sign * SLIPPAGE_PTS
    gross_pts = sign * (fill_exit - fill_entry)
    commission_pts = (2 * COMMISSION_PER_SIDE_USD) / POINT_VALUE_USD
    net_pts = gross_pts - commission_pts
    return net_pts / risk, net_pts * POINT_VALUE_USD


def sweep_targets(entries: pd.DataFrame, target_rs: list[float]) -> pd.DataFrame:
    """One bar-scan per entry (the stop level is the same regardless of
    target R), evaluating every target_r simultaneously -- avoids
    re-scanning the full history once per target value in a sweep."""
    cfg = SessionConfig.from_yaml(SESSIONS_YAML)
    price_df = load_price_data()

    rows = []
    for _, e in entries.iterrows():
        risk = abs(e["entry_price"] - e["stop_price"])
        if risk == 0:
            continue
        sign = 1 if e["direction"] == "long" else -1
        targets = {r: e["entry_price"] + sign * r * risk for r in target_rs}
        pending = set(target_rs)
        resolved: dict[float, tuple] = {}

        d = e["session_date"]
        day_bars = price_df.loc[str(d) : str(d) + " 23:59:59"]
        time_stop = pd.Timestamp.combine(d, TIME_STOP_LOCAL).tz_localize(cfg.tz).astimezone("UTC")
        window = day_bars.loc[
            e["entry_ts"] + pd.Timedelta(minutes=1) : time_stop - pd.Timedelta(microseconds=1)
        ]

        for ts, bar in window.iterrows():
            hit_stop = bar["low"] <= e["stop_price"] if e["direction"] == "long" else bar["high"] >= e["stop_price"]
            if hit_stop:
                for r in pending:
                    resolved[r] = (ts, e["stop_price"], "stop")
                pending = set()
                break
            still_pending = set()
            for r in pending:
                hit_target = (
                    bar["high"] >= targets[r] if e["direction"] == "long" else bar["low"] <= targets[r]
                )
                if hit_target:
                    resolved[r] = (ts, targets[r], "target")
                else:
                    still_pending.add(r)
            pending = still_pending
            if not pending:
                break

        if pending:
            last = day_bars.loc[: time_stop - pd.Timedelta(microseconds=1)].iloc[-1]
            for r in pending:
                resolved[r] = (last.name, last["close"], "time")

        for r, (exit_ts, exit_price, exit_reason) in resolved.items():
            r_multiple, net_usd = _cost_adjust(e["entry_price"], exit_price, sign, risk)
            rows.append(
                {
                    "target_r": r,
                    "session_date": d,
                    "anchor": e["anchor"],
                    "setup": e["setup"],
                    "direction": e["direction"],
                    "exit_reason": exit_reason,
                    "r_multiple": r_multiple,
                    "net_usd": net_usd,
                    "win": net_usd > 0,
                }
            )

    return pd.DataFrame(rows)


def simulate_trades(entries: pd.DataFrame) -> pd.DataFrame:
    cfg = SessionConfig.from_yaml(SESSIONS_YAML)
    price_df = load_price_data()

    rows = []
    for _, e in entries.iterrows():
        risk = abs(e["entry_price"] - e["stop_price"])
        if risk == 0:
            continue
        sign = 1 if e["direction"] == "long" else -1
        target_price = e["entry_price"] + sign * TARGET_R * risk

        d = e["session_date"]
        day_bars = price_df.loc[str(d) : str(d) + " 23:59:59"]
        time_stop = pd.Timestamp.combine(d, TIME_STOP_LOCAL).tz_localize(cfg.tz).astimezone("UTC")

        exit_ts, exit_price, exit_reason = _simulate_one(
            day_bars, e["entry_ts"], e["stop_price"], target_price, e["direction"], time_stop
        )

        fill_entry = e["entry_price"] + sign * SLIPPAGE_PTS
        fill_exit = exit_price - sign * SLIPPAGE_PTS
        gross_pts = sign * (fill_exit - fill_entry)
        commission_pts = (2 * COMMISSION_PER_SIDE_USD) / POINT_VALUE_USD
        net_pts = gross_pts - commission_pts
        net_usd = net_pts * POINT_VALUE_USD

        rows.append(
            {
                "session_date": d,
                "anchor": e["anchor"],
                "setup": e["setup"],
                "direction": e["direction"],
                "entry_ts": e["entry_ts"],
                "entry_price": e["entry_price"],
                "stop_price": e["stop_price"],
                "target_price": target_price,
                "exit_ts": exit_ts,
                "exit_price": exit_price,
                "exit_reason": exit_reason,
                "r_multiple": net_pts / risk,
                "net_usd": net_usd,
                "win": net_usd > 0,
            }
        )

    return pd.DataFrame(rows)
