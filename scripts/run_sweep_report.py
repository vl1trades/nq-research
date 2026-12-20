"""Report on the stop/target sweep (data/processed/backtest_sweep.parquet).

For each (setup, anchor, target_r) combination: overall expectancy, and
whether the sign is consistent across all 3 regimes -- a combination
that's only positive on average because of one lucky regime is a
red flag for overfitting, not a real edge.

Usage: uv run --native-tls python scripts/run_sweep_report.py
"""

from __future__ import annotations

import pandas as pd

REGIMES = [
    ("2010-2015", "2010-06-06", "2015-12-31"),
    ("2016-2020", "2016-01-01", "2020-12-31"),
    ("2021-2026", "2021-01-01", "2026-08-06"),
]


def regime_signs(trades: pd.DataFrame) -> str:
    signs = []
    for _, start, end in REGIMES:
        mask = (trades["session_date"].astype(str) >= start) & (trades["session_date"].astype(str) <= end)
        r = trades.loc[mask, "r_multiple"].mean()
        signs.append("+" if r > 0 else "-")
    return "".join(signs)


def main() -> None:
    df = pd.read_parquet("data/processed/backtest_sweep.parquet")

    rows = []
    for (setup, anchor, target_r), g in df.groupby(["setup", "anchor", "target_r"]):
        rows.append(
            {
                "setup": setup,
                "anchor": anchor,
                "target_r": target_r,
                "n": len(g),
                "win_rate": g["win"].mean(),
                "expectancy_r": g["r_multiple"].mean(),
                "expectancy_usd": g["net_usd"].mean(),
                "regime_signs": regime_signs(g),
            }
        )
    report = pd.DataFrame(rows).sort_values(["setup", "anchor", "target_r"])
    pd.set_option("display.max_rows", None)
    pd.set_option("display.width", 200)
    print(report.to_string(index=False, float_format=lambda x: f"{x:,.4f}"))

    print("\n--- combinations positive overall AND positive in all 3 regimes ('+++') ---")
    winners = report[(report["expectancy_r"] > 0) & (report["regime_signs"] == "+++")]
    print(winners.to_string(index=False) if len(winners) else "(none)")


if __name__ == "__main__":
    main()
