"""Opening Range Breakout (ORB) setup detection, off both session anchors.

Rule (see CLAUDE.md conversation for the full reasoning):
- Opening range = high/low of price during the anchor's 15-minute window
  (macro_opening_range / cash_opening_range in config/sessions.yaml).
- Breakout = first subsequent bar whose high trades above the OR high
  (long) or low trades below the OR low (short) -- trade-through, not
  close-through, so every occurrence gets flagged.
- First occurrence only per session per anchor; the search window is
  capped at 16:00 ET (the standard RTH close) so a setup is scoped to
  "the NY morning session", not an arbitrary hold into the next session.
- Detected on the *unadjusted* (real, actual front-contract) prices in
  continuous_ours -- the back-adjusted columns are for cross-roll return
  continuity, not for identifying the real price level a setup fired at.
- macro and cash anchors are scanned and tagged independently, never
  pooled, per CLAUDE.md's "Key Decision: Two Session Anchors".
"""

from __future__ import annotations

from datetime import time
from pathlib import Path

import pandas as pd
import pandas_market_calendars as mcal

from nqlab.config import SessionConfig
from nqlab.data.quality import KNOWN_HOLIDAY_ZERO_SESSIONS, KNOWN_MISSING_SESSIONS

PROJECT_ROOT = Path(__file__).resolve().parents[3]
CONTINUOUS_OURS_DIR = (
    PROJECT_ROOT / "data" / "processed" / "ohlcv_1m" / "continuous_ours"
).as_posix()
SESSIONS_YAML = PROJECT_ROOT / "config" / "sessions.yaml"

# Standard RTH close. Caps the breakout search to "the NY morning
# session" rather than letting a setup search run into the overnight
# session -- a deliberate scope choice, not a data constraint.
SEARCH_END_LOCAL = time(16, 0)

ANCHOR_WINDOWS = {"macro": "macro_opening_range", "cash": "cash_opening_range"}

KNOWN_ZERO_SESSIONS = KNOWN_MISSING_SESSIONS | KNOWN_HOLIDAY_ZERO_SESSIONS


def load_price_data() -> pd.DataFrame:
    """Unadjusted (real price) columns from continuous_ours, indexed by
    ts_event for fast date-range slicing."""
    df = pd.read_parquet(
        CONTINUOUS_OURS_DIR, columns=["ts_event", "open", "high", "low", "close", "front_contract"]
    )
    df = df.set_index("ts_event").sort_index()
    return df


def trading_dates(start: str, end: str) -> list:
    cal = mcal.get_calendar("CME_Equity")
    sched = cal.schedule(start_date=start, end_date=end)
    labels = sched.index.strftime("%Y-%m-%d")
    dates = sched.index[~labels.isin(KNOWN_ZERO_SESSIONS)]
    return list(dates.date)


def _scan_one(df: pd.DataFrame, day_bars: pd.DataFrame, or_start, or_end, search_end) -> dict | None:
    or_bars = day_bars.loc[or_start : or_end - pd.Timedelta(microseconds=1)]
    if or_bars.empty:
        return None
    or_high, or_low = or_bars["high"].max(), or_bars["low"].min()

    search_bars = day_bars.loc[or_end : search_end - pd.Timedelta(microseconds=1)]
    breakout_ts = None
    breakout_direction = None
    breakout_price = None
    for ts, bar in search_bars.iterrows():
        breached_up = bar["high"] > or_high
        breached_down = bar["low"] < or_low
        if breached_up and breached_down:
            # Same bar breached both sides -- take whichever extreme
            # moved further beyond its level as the more decisive break.
            up_extent = bar["high"] - or_high
            down_extent = or_low - bar["low"]
            if up_extent >= down_extent:
                breakout_ts, breakout_direction, breakout_price = ts, "long", bar["high"]
            else:
                breakout_ts, breakout_direction, breakout_price = ts, "short", bar["low"]
            break
        elif breached_up:
            breakout_ts, breakout_direction, breakout_price = ts, "long", bar["high"]
            break
        elif breached_down:
            breakout_ts, breakout_direction, breakout_price = ts, "short", bar["low"]
            break

    return {
        "or_start": or_start,
        "or_end": or_end,
        "or_high": or_high,
        "or_low": or_low,
        "front_contract": or_bars["front_contract"].iloc[-1],
        "breakout_ts": breakout_ts,
        "breakout_direction": breakout_direction,
        "breakout_price": breakout_price,
    }


def scan_orb(start: str, end: str) -> pd.DataFrame:
    cfg = SessionConfig.from_yaml(SESSIONS_YAML)
    df = load_price_data()
    dates = trading_dates(start, end)

    rows = []
    for d in dates:
        day_bars = df.loc[str(d) : str(d) + " 23:59:59"]
        if day_bars.empty:
            continue
        for anchor_name, window_name in ANCHOR_WINDOWS.items():
            window = cfg.window(window_name)
            or_start, or_end = window.to_utc_bounds(d, cfg.tz)
            search_end = pd.Timestamp.combine(d, SEARCH_END_LOCAL).tz_localize(cfg.tz).astimezone("UTC")

            result = _scan_one(df, day_bars, or_start, or_end, search_end)
            if result is None:
                continue
            result["session_date"] = d
            result["anchor"] = anchor_name
            rows.append(result)

    out = pd.DataFrame(rows)
    cols = [
        "session_date", "anchor", "or_start", "or_end", "or_high", "or_low",
        "front_contract", "breakout_ts", "breakout_direction", "breakout_price",
    ]
    return out[cols]
