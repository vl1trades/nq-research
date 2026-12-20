"""Data quality checks for the processed OHLCV-1m Parquet.

Two independent checks:
- OHLC sanity: structural invariants that must always hold (high is the
  max, low is the min, no negative/zero prices or volume).
- Session continuity: actual bar count per CME trading session, compared
  against the CME_Equity calendar. CME sessions span midnight UTC (the
  overnight session opens Sunday evening), so sessions must be joined by
  market_open/market_close, not naive calendar-date grouping.

Zero bars in a session is not automatically a problem -- pandas_market_
calendars' CME_Equity template includes some US federal holidays as
short/valid sessions even though NQ doesn't trade on them at all. Real
gaps are cross-checked against the raw per-contract data (see CLAUDE.md
Step 1.3 notes) before being treated as vendor outages rather than
expected closures.
"""

from __future__ import annotations

from pathlib import Path

import duckdb
import pandas_market_calendars as mcal

PROCESSED_DIR = Path(__file__).resolve().parents[3] / "data" / "processed"
CONTINUOUS_GLOB = (PROCESSED_DIR / "ohlcv_1m" / "continuous" / "**" / "*.parquet").as_posix()
OUTRIGHT_GLOB = (
    PROCESSED_DIR / "ohlcv_1m" / "individual" / "kind=outright" / "**" / "*.parquet"
).as_posix()

# Confirmed vendor outages: zero bars in the continuous series AND zero
# bars in the underlying front-month outright contract for that session,
# so this isn't a continuous-roll construction artifact -- the raw feed
# itself has a hole here. Found during the Step 1.3 review on the
# 2026-08-06 pull; re-verify this list if the raw data is ever re-pulled.
KNOWN_MISSING_SESSIONS = {
    "2014-06-12",
    "2014-06-13",
    "2014-09-23",
    "2014-09-24",
    "2014-09-25",
    "2014-12-31",
}

# Meaningfully reduced bar count (well below a normal session) but not
# fully missing. Session labels (market_close date).
KNOWN_THIN_SESSIONS = {
    "2020-02-28",  # unexplained partial-day thinning
    "2020-06-30",  # unexplained partial-day thinning
    "2025-11-28",  # day after Thanksgiving, early close
    "2012-04-06",  # Good Friday, partial session (not a full closure)
    "2015-04-03",  # Good Friday, partial session (not a full closure)
    "2014-09-26",  # first session back after the 2014-09-23/24/25 outage
    "2011-12-27",  # day after Christmas, holiday-week thin trading
    "2012-01-03",  # day after New Year's, holiday-week thin trading
    "2012-12-26",  # day after Christmas, holiday-week thin trading
    "2013-01-02",  # day after New Year's, holiday-week thin trading
    "2013-12-26",  # day after Christmas, holiday-week thin trading
    "2014-01-02",  # day after New Year's, holiday-week thin trading
}

# pandas_market_calendars' CME_Equity template lists some US holidays as
# nominal short sessions even though NQ doesn't trade on them at all, and
# is missing others entirely (Good Friday isn't a federal holiday but CME
# equity index products are closed for it). Session labels (market_close
# date) for the zero-bar holiday closures found in the 2010-06-06 to
# 2026-08-06 pull -- confirmed by inspection, not derived from a holiday
# calendar library, since neither USFederalHolidayCalendar nor the mcal
# template matched this set exactly.
KNOWN_HOLIDAY_ZERO_SESSIONS = {
    "2012-11-22",  # Thanksgiving
    "2013-01-21",  # MLK Day
    "2013-02-18",  # Presidents Day
    "2013-05-27",  # Memorial Day
    "2013-07-04",  # Independence Day
    "2013-09-02",  # Labor Day
    "2013-11-28",  # Thanksgiving
    "2014-01-20",  # MLK Day
    "2014-02-17",  # Presidents Day
    "2024-03-29",  # Good Friday
    "2025-04-18",  # Good Friday
}


def ohlc_sanity_violations(parquet_glob: str) -> dict[str, int]:
    con = duckdb.connect()
    row = con.execute(
        f"""
        SELECT
          sum(CASE WHEN high < greatest(open, close) THEN 1 ELSE 0 END) AS high_violation,
          sum(CASE WHEN low > least(open, close) THEN 1 ELSE 0 END) AS low_violation,
          sum(CASE WHEN high < low THEN 1 ELSE 0 END) AS high_lt_low,
          sum(CASE WHEN volume < 0 THEN 1 ELSE 0 END) AS neg_volume,
          sum(CASE WHEN open <= 0 OR close <= 0 OR high <= 0 OR low <= 0 THEN 1 ELSE 0 END)
            AS nonpositive_price
        FROM read_parquet('{parquet_glob}')
        """
    ).fetchone()
    con.close()
    cols = ["high_violation", "low_violation", "high_lt_low", "neg_volume", "nonpositive_price"]
    return dict(zip(cols, row))


def contract_expiration_dates() -> set[str]:
    """Distinct outright contract expiration dates (as 'YYYY-MM-DD'
    strings). NQ index futures settle to a special opening quotation on
    expiration day and stop trading the normal near-24h session, so the
    continuous series is expected to be thin on and around these dates --
    not a data quality issue."""
    con = duckdb.connect()
    rows = con.execute(
        f"SELECT DISTINCT expiration::date AS d FROM read_parquet('{OUTRIGHT_GLOB}')"
    ).fetchall()
    con.close()
    return {str(r[0]) for r in rows}


def session_bar_counts(start: str, end: str, parquet_glob: str = CONTINUOUS_GLOB):
    """One row per CME trading session in [start, end] with the actual bar
    count found in `parquet_glob`. Returns a pandas DataFrame."""
    cal = mcal.get_calendar("CME_Equity")
    sched = cal.schedule(start_date=start, end_date=end)[["market_open", "market_close"]]

    con = duckdb.connect()
    con.execute("SET TimeZone='UTC'")
    con.register("sessions", sched.reset_index(drop=True))
    df = con.execute(
        f"""
        SELECT s.market_open, s.market_close, count(b.ts_event) AS bar_count
        FROM sessions s
        LEFT JOIN read_parquet('{parquet_glob}') b
          ON b.ts_event >= s.market_open AND b.ts_event < s.market_close
        GROUP BY s.market_open, s.market_close
        ORDER BY s.market_open
        """
    ).df()
    con.close()
    return df
