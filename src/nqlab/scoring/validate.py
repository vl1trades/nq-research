"""Validate the score: does expectancy actually track it, and does that
hold out of sample (not just on the data the factor directions were read
off of)?

fit_directions() re-derives the three directional lookups in score.py
from a given (training-only) slice of trades, so out_of_sample_report()
can fit on an early window and check purely on a later, unseen window --
the legitimate test, as opposed to validating against the same history
the directions were eyeballed from.
"""

from __future__ import annotations

import pandas as pd

from nqlab.scoring.score import ScoreWeights, compute_score


def quintile_report(trades: pd.DataFrame, score: pd.Series) -> pd.DataFrame:
    df = trades.copy()
    df["score"] = score
    df["quintile"] = pd.qcut(df["score"], 5, labels=["Q1_low", "Q2", "Q3", "Q4", "Q5_high"])

    rows = []
    for q, g in df.groupby("quintile", observed=True):
        rows.append({"quintile": q, "n": len(g), "win_rate": g["win"].mean(), "exp_r": g["r_multiple"].mean()})
    report = pd.DataFrame(rows)

    # groupby on a Categorical column iterates in category order (Q1..Q5),
    # so the report rows are already rank-ordered -- no need to re-derive
    # rank from the (non-categorical) column in the assembled report.
    # rank is already a clean 0..n-1 sequence, so plain (Pearson)
    # correlation against it is exactly Spearman's rho -- avoids a scipy
    # dependency that pandas' method="spearman" would otherwise pull in.
    rank = pd.Series(range(len(report)), index=report.index)
    report.attrs["spearman_corr"] = rank.corr(report["exp_r"])
    return report


def fit_directions(train: pd.DataFrame) -> dict:
    anchor_means = train.groupby("anchor")["r_multiple"].mean()
    anchor_score = {a: (1.0 if v == anchor_means.max() else -1.0) for a, v in anchor_means.items()}

    tier_direction = {}
    for setup, g in train.groupby("setup"):
        corr = g["tier"].corr(g["r_multiple"])
        tier_direction[setup] = 1.0 if corr > 0 else -1.0

    dow_means = train.groupby("dow")["r_multiple"].mean().sort_values(ascending=False)
    n = len(dow_means)
    dow_score = {
        day: 1.0 - 2.0 * i / (n - 1) if n > 1 else 0.0 for i, day in enumerate(dow_means.index)
    }

    return {"anchor_score": anchor_score, "tier_direction": tier_direction, "dow_score": dow_score}


def out_of_sample_report(
    trades: pd.DataFrame, train_end: str, test_start: str, weights: ScoreWeights = ScoreWeights()
) -> pd.DataFrame:
    train = trades[trades["session_date"].astype(str) <= train_end]
    test = trades[trades["session_date"].astype(str) >= test_start]

    directions = fit_directions(train)
    test_score = compute_score(test, weights, **directions)
    report = quintile_report(test, test_score)
    report.attrs["directions"] = directions
    return report
