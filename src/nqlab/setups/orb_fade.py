"""Failed-break / fade setup: the ORB breakout (setup 1) reverses hard
enough to trade through the OPPOSITE opening-range level before the
session's search window closes.

Built on top of the ORB scan rather than re-deriving the opening range
from scratch -- same OR, same anchors, same 16:00 ET search cutoff, just
watching what happens after the initial breakout.

Rule:
- Precondition: an ORB breakout already fired in direction D.
- Fade trigger: after the initial breakout, the first subsequent bar to
  trade through the OPPOSITE OR level (a full range reversal), not just
  a re-entry into the range -- a stronger, less noise-prone signal than
  "closed back inside the range."
- fade_direction is the opposite of the initial breakout direction.
- Only sessions where an initial breakout fired are candidates (no
  breakout means nothing to fail).
"""

from __future__ import annotations

import pandas as pd

from nqlab.config import SessionConfig
from nqlab.setups.orb import SEARCH_END_LOCAL, SESSIONS_YAML, load_price_data, scan_orb


def _first_opposite_breach(day_bars: pd.DataFrame, or_high: float, or_low: float, initial_direction: str):
    if initial_direction == "long":
        breached = day_bars[day_bars["low"] < or_low]
        if breached.empty:
            return None, None, None
        ts = breached.index[0]
        return ts, "short", breached.iloc[0]["low"]
    else:
        breached = day_bars[day_bars["high"] > or_high]
        if breached.empty:
            return None, None, None
        ts = breached.index[0]
        return ts, "long", breached.iloc[0]["high"]


def scan_orb_fade(start: str, end: str, orb_setups: pd.DataFrame | None = None) -> pd.DataFrame:
    if orb_setups is None:
        orb_setups = scan_orb(start, end)

    cfg = SessionConfig.from_yaml(SESSIONS_YAML)
    df = load_price_data()
    fired = orb_setups.dropna(subset=["breakout_ts"]).copy()

    rows = []
    for _, row in fired.iterrows():
        d = row["session_date"]
        day_bars = df.loc[str(d) : str(d) + " 23:59:59"]
        search_end = pd.Timestamp.combine(d, SEARCH_END_LOCAL).tz_localize(cfg.tz).astimezone("UTC")

        after_breakout = day_bars.loc[
            row["breakout_ts"] + pd.Timedelta(minutes=1) : search_end - pd.Timedelta(microseconds=1)
        ]
        fade_ts, fade_direction, fade_price = _first_opposite_breach(
            after_breakout, row["or_high"], row["or_low"], row["breakout_direction"]
        )

        rows.append(
            {
                "session_date": d,
                "anchor": row["anchor"],
                "or_high": row["or_high"],
                "or_low": row["or_low"],
                "front_contract": row["front_contract"],
                "initial_ts": row["breakout_ts"],
                "initial_direction": row["breakout_direction"],
                "initial_price": row["breakout_price"],
                "fade_ts": fade_ts,
                "fade_direction": fade_direction,
                "fade_price": fade_price,
            }
        )

    out = pd.DataFrame(rows)
    cols = [
        "session_date", "anchor", "or_high", "or_low", "front_contract",
        "initial_ts", "initial_direction", "initial_price",
        "fade_ts", "fade_direction", "fade_price",
    ]
    return out[cols]
