"""Score report: in-sample sanity check + the real out-of-sample test
(directions fit on 2010-2020, validated purely on 2021-2026).

Adjust ScoreWeights below and re-run to see the effect immediately --
this is meant to be fast to iterate on, per the original Phase 4 goal.

Usage: uv run --native-tls python scripts/run_scoring.py
"""

from __future__ import annotations

import pandas as pd

from nqlab.scoring.score import ScoreWeights, compute_score
from nqlab.scoring.validate import out_of_sample_report, quintile_report

# Edit these and re-run to explore -- e.g. try emphasizing tier more
# heavily, or dropping day-of-week entirely (dow=0).
WEIGHTS = ScoreWeights(anchor=1.0, tier=1.0, or_width=1.0, dow=0.5)


def main() -> None:
    enriched = pd.read_parquet("data/processed/scoring_trades.parquet")

    print("=== in-sample (full-history-derived defaults -- sanity check, not a real test) ===")
    score = compute_score(enriched, WEIGHTS)
    report = quintile_report(enriched, score)
    print(report.to_string(index=False))
    print(f"spearman corr: {report.attrs['spearman_corr']:.3f}\n")

    print("=== out-of-sample (directions fit on 2010-2020, tested on 2021-2026 -- the real test) ===")
    oos_report = out_of_sample_report(enriched, train_end="2020-12-31", test_start="2021-01-01", weights=WEIGHTS)
    print(oos_report.to_string(index=False))
    print(f"spearman corr: {oos_report.attrs['spearman_corr']:.3f}")
    print(f"directions fit on train: {oos_report.attrs['directions']}")


if __name__ == "__main__":
    main()
