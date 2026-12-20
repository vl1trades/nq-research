"""Build our own roll schedule and back-adjusted continuous series from
the downloaded outright contracts, per CLAUDE.md's "Key Decision:
Contract Rolls" -- computed in our own code, not trusted from the
vendor's NQ.c.0 as a black box.

Writes:
- data/processed/rolls.parquet -- the roll schedule with ratios, auditable
- data/processed/ohlcv_1m/continuous_ours/year=YYYY/ -- unadjusted
  (raw-price, stitched) and back-adjusted columns side by side

The vendor's own data/processed/ohlcv_1m/continuous/ (NQ.c.0) and the
per-contract data/processed/ohlcv_1m/individual/ are left untouched --
per the architectural rule, the adjusted series is additive, never a
replacement for the raw inputs it's derived from.
"""

from __future__ import annotations

from pathlib import Path

from nqlab.data.rolls import (
    back_adjust_ratio,
    build_unadjusted_continuous,
    compute_roll_ratios,
    compute_roll_schedule,
    session_contract_volume,
)

START = "2010-06-06"
END = "2026-08-06"
PROCESSED_DIR = Path(__file__).resolve().parent.parent / "data" / "processed"


def main() -> None:
    print("Computing per-session per-contract volume...")
    sv = session_contract_volume(START, END)

    print("Detecting rolls (2-consecutive-session volume crossover)...")
    schedule = compute_roll_schedule(sv)
    print(f"  {len(schedule)} rolls detected")

    print("Pricing each roll (ratio = incoming contract close / outgoing contract close)...")
    schedule = compute_roll_ratios(schedule)
    schedule.to_parquet(PROCESSED_DIR / "rolls.parquet", index=False)
    print(f"  wrote {PROCESSED_DIR / 'rolls.parquet'}")

    first_contract = sv.loc[sv["session_date"] == sv["session_date"].min(), :].pipe(
        lambda df: df.loc[df["session_volume"].idxmax(), "contract_label"]
    )
    print(f"Stitching unadjusted continuous series (seed contract: {first_contract})...")
    unadjusted = build_unadjusted_continuous(schedule, first_contract)
    print(f"  {len(unadjusted)} bars")

    print("Applying ratio back-adjustment (cumulative, working backward from latest roll)...")
    adjusted = back_adjust_ratio(unadjusted, schedule)

    out_dir = PROCESSED_DIR / "ohlcv_1m" / "continuous_ours"
    if out_dir.exists():
        raise FileExistsError(f"{out_dir} already exists -- remove it first to rebuild.")

    adjusted["year"] = adjusted["ts_event"].dt.year
    adjusted.to_parquet(out_dir, partition_cols=["year"], index=False)
    print(f"  wrote {out_dir}")


if __name__ == "__main__":
    main()
