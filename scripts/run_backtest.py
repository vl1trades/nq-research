"""Full backtest report: ORB breakout and ORB fade, macro and cash
anchors, over the full 2010-2026 pull, plus a regime breakdown to check
whether results hold up across different market periods (the
"walk-forward" concern here -- these rules have no free parameters fit
to the data, so the risk is regime-dependence, not overfitting).

Usage: uv run --native-tls python scripts/run_backtest.py
"""

from __future__ import annotations

import pandas as pd

from nqlab.backtest.metrics import summarize, summarize_by_period

REGIMES = [
    ("2010-2015", "2010-06-06", "2015-12-31"),
    ("2016-2020", "2016-01-01", "2020-12-31"),
    ("2021-2026", "2021-01-01", "2026-08-06"),
]


def main() -> None:
    bo = pd.read_parquet("data/processed/backtest_orb_breakout.parquet")
    fd = pd.read_parquet("data/processed/backtest_orb_fade.parquet")

    for label, trades in [("ORB BREAKOUT", bo), ("ORB FADE", fd)]:
        print(f"\n{'=' * 60}\n{label}\n{'=' * 60}")
        for anchor in ["macro", "cash"]:
            subset = trades[trades["anchor"] == anchor]
            s = summarize(subset)
            print(f"\n--- {anchor} (n={s['n_trades']}) ---")
            print(f"  win_rate:        {s['win_rate']:.1%}")
            print(f"  expectancy:      {s['expectancy_r']:+.3f}R  (${s['expectancy_usd']:+.0f}/trade)")
            print(f"  total P&L:       ${s['total_pnl_usd']:+,.0f}")
            print(f"  max drawdown:    ${s['max_drawdown_usd']:,.0f}")
            print(f"  sharpe (trade):  {s['sharpe']:.2f}")
            print(f"  exits:           {s['exit_reason_counts']}")

            print(f"  by regime:")
            print(summarize_by_period(subset, REGIMES).to_string(float_format=lambda x: f"{x:,.3f}"))


if __name__ == "__main__":
    main()
