"""Roll-schedule detection and ratio back-adjustment for the NQ continuous
series, computed from our own downloaded outright contract data rather
than trusted from the vendor's NQ.c.0 construction (see CLAUDE.md "Key
Decision: Contract Rolls").

Roll trigger: the front contract loses volume leadership to another
outright contract for two straight sessions. This mirrors how real
liquidity migration happens ahead of a quarterly expiration and avoids
rolling on a single noisy day.
"""

from __future__ import annotations

from pathlib import Path

import duckdb
import pandas as pd
import pandas_market_calendars as mcal

PROCESSED_DIR = Path(__file__).resolve().parents[3] / "data" / "processed"
OUTRIGHT_GLOB = (
    PROCESSED_DIR / "ohlcv_1m" / "individual" / "kind=outright" / "**" / "*.parquet"
).as_posix()


def session_contract_volume(start: str, end: str) -> pd.DataFrame:
    """One row per (session_date, contract_label) with that session's
    total volume for the contract. Sessions are CME trading sessions
    (span midnight UTC), not naive calendar dates."""
    cal = mcal.get_calendar("CME_Equity")
    sched = cal.schedule(start_date=start, end_date=end)[["market_open", "market_close"]]
    sched = sched.reset_index(drop=True)

    con = duckdb.connect()
    con.execute("SET TimeZone='UTC'")
    con.register("sessions", sched)
    df = con.execute(
        f"""
        SELECT s.market_close::date AS session_date, o.contract_label,
               sum(o.volume) AS session_volume
        FROM sessions s
        JOIN read_parquet('{OUTRIGHT_GLOB}') o
          ON o.ts_event >= s.market_open AND o.ts_event < s.market_close
        GROUP BY s.market_close::date, o.contract_label
        ORDER BY session_date
        """
    ).df()
    con.close()
    return df


def compute_roll_schedule(session_volume: pd.DataFrame) -> pd.DataFrame:
    """Volume-crossover roll detection: front contract rolls to a
    challenger once the challenger has out-volumed the front for two
    consecutive sessions. Returns one row per roll event: roll_date
    (first session the new contract is front), from_contract, to_contract.
    """
    pivot = session_volume.pivot(
        index="session_date", columns="contract_label", values="session_volume"
    ).fillna(0.0)
    pivot = pivot.sort_index()

    front = pivot.iloc[0].idxmax()
    candidate: str | None = None
    consecutive = 0
    roll_events: list[dict] = []

    for session_date, row in pivot.iloc[1:].iterrows():
        others = row.drop(labels=[front], errors="ignore")
        if others.empty or others.max() <= 0:
            candidate, consecutive = None, 0
            continue

        leader = others.idxmax()
        leader_vol = others.max()
        front_vol = row.get(front, 0.0)

        if leader_vol > front_vol:
            if leader == candidate:
                consecutive += 1
            else:
                candidate, consecutive = leader, 1

            if consecutive >= 2:
                roll_events.append(
                    {"roll_date": session_date, "from_contract": front, "to_contract": candidate}
                )
                front = candidate
                candidate, consecutive = None, 0
        else:
            candidate, consecutive = None, 0

    return pd.DataFrame(roll_events)


def build_unadjusted_continuous(roll_schedule: pd.DataFrame, first_contract: str) -> pd.DataFrame:
    """Stitch each session's designated front contract's own 1-minute
    bars into a single unadjusted (raw-price) continuous series, per our
    own roll schedule -- no price adjustment applied yet."""
    con = duckdb.connect()
    con.execute("SET TimeZone='UTC'")

    segments = [{"contract_label": first_contract, "from_date": None, "to_date": None}]
    for _, r in roll_schedule.iterrows():
        segments[-1]["to_date"] = r["roll_date"]
        segments.append(
            {"contract_label": r["to_contract"], "from_date": r["roll_date"], "to_date": None}
        )

    frames = []
    for seg in segments:
        clauses = [f"contract_label = '{seg['contract_label']}'"]
        if seg["from_date"] is not None:
            clauses.append(f"ts_event >= TIMESTAMP '{seg['from_date']}'")
        if seg["to_date"] is not None:
            clauses.append(f"ts_event < TIMESTAMP '{seg['to_date']}'")
        where = " AND ".join(clauses)
        df = con.execute(
            f"""
            SELECT ts_event, contract_label, open, high, low, close, volume
            FROM read_parquet('{OUTRIGHT_GLOB}')
            WHERE {where}
            ORDER BY ts_event
            """
        ).df()
        frames.append(df)
    con.close()

    out = pd.concat(frames, ignore_index=True).sort_values("ts_event").reset_index(drop=True)
    out = out.rename(columns={"contract_label": "front_contract"})
    return out


def compute_roll_ratios(roll_schedule: pd.DataFrame) -> pd.DataFrame:
    """For each roll, price both the outgoing and incoming contract at the
    same moment -- the close of the last bar strictly before roll_date --
    and add a 'ratio' column (to_contract close / from_contract close).
    Both contracts are actively trading at that point (the incoming
    contract already led volume for two sessions by construction), so
    this is a fair like-for-like price, unlike comparing prices from two
    different sessions."""
    con = duckdb.connect()
    con.execute("SET TimeZone='UTC'")
    ratios = []
    for _, r in roll_schedule.iterrows():
        roll_ts = pd.Timestamp(r["roll_date"], tz="UTC")
        row = con.execute(
            f"""
            SELECT
              (SELECT close FROM read_parquet('{OUTRIGHT_GLOB}')
               WHERE contract_label = '{r['from_contract']}' AND ts_event < TIMESTAMP '{roll_ts}'
               ORDER BY ts_event DESC LIMIT 1) AS from_close,
              (SELECT close FROM read_parquet('{OUTRIGHT_GLOB}')
               WHERE contract_label = '{r['to_contract']}' AND ts_event < TIMESTAMP '{roll_ts}'
               ORDER BY ts_event DESC LIMIT 1) AS to_close
            """
        ).fetchone()
        from_close, to_close = row
        ratios.append(to_close / from_close if from_close and to_close else None)
    con.close()

    out = roll_schedule.copy()
    out["ratio"] = ratios
    return out


def back_adjust_ratio(unadjusted: pd.DataFrame, roll_schedule_with_ratios: pd.DataFrame) -> pd.DataFrame:
    """Ratio (multiplicative) back-adjustment: at each roll, scale every
    bar strictly before the roll by the precomputed ratio (see
    compute_roll_ratios), applied cumulatively working backward from the
    most recent roll. This keeps % returns accurate across the whole
    history and anchors today's adjusted price to today's real
    front-contract price (nothing is adjusted after the last roll)."""
    adj = unadjusted.copy()
    for col in ("open", "high", "low", "close"):
        adj[f"adj_{col}"] = adj[col].astype(float)

    for _, r in roll_schedule_with_ratios.sort_values("roll_date", ascending=False).iterrows():
        if pd.isna(r["ratio"]):
            continue
        roll_ts = pd.Timestamp(r["roll_date"], tz="UTC")
        before = adj["ts_event"] < roll_ts
        for col in ("open", "high", "low", "close"):
            adj.loc[before, f"adj_{col}"] *= r["ratio"]

    return adj
