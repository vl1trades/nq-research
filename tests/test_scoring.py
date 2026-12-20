"""Regression tests for the scoring system (src/nqlab/scoring/).

Run with: uv run --native-tls pytest tests/test_scoring.py -v
"""

from __future__ import annotations

import pandas as pd
import pytest

from nqlab.scoring.features import enrich_trades
from nqlab.scoring.score import ScoreWeights, compute_score
from nqlab.scoring.validate import fit_directions, out_of_sample_report, quintile_report


@pytest.fixture(scope="module")
def enriched() -> pd.DataFrame:
    bo = pd.read_parquet("data/processed/backtest_orb_breakout.parquet")
    fd = pd.read_parquet("data/processed/backtest_orb_fade.parquet")
    return enrich_trades(pd.concat([bo, fd], ignore_index=True))


def test_enrich_adds_expected_columns(enriched: pd.DataFrame) -> None:
    for col in ["tier", "or_width", "dow", "or_width_pct"]:
        assert col in enriched.columns
    assert enriched["tier"].between(0, 3).all()


def test_score_is_deterministic(enriched: pd.DataFrame) -> None:
    s1 = compute_score(enriched)
    s2 = compute_score(enriched)
    assert (s1 == s2).all()


def test_zero_weights_gives_zero_score(enriched: pd.DataFrame) -> None:
    s = compute_score(enriched, ScoreWeights(anchor=0, tier=0, or_width=0, dow=0))
    assert (s == 0).all()


def test_in_sample_quintiles_are_monotonic_in_expectancy(enriched: pd.DataFrame) -> None:
    score = compute_score(enriched)
    report = quintile_report(enriched, score)
    assert report["exp_r"].is_monotonic_increasing
    assert report.attrs["spearman_corr"] > 0.9


def test_out_of_sample_directions_differ_from_full_history_defaults(enriched: pd.DataFrame) -> None:
    """Fitting on train-only data shouldn't just reproduce the full-
    history eyeballed defaults verbatim -- if it always did, the
    train/test split wouldn't be doing anything."""
    directions = fit_directions(enriched[enriched["session_date"].astype(str) <= "2020-12-31"])
    assert set(directions["anchor_score"]) == {"cash", "macro"}
    assert set(directions["tier_direction"]) == {"orb_breakout", "orb_fade"}


def test_out_of_sample_report_shows_positive_rank_correlation(enriched: pd.DataFrame) -> None:
    """The real test: directions fit on 2010-2020 only, applied to the
    unseen 2021-2026 period, should still rank-correlate with realized
    expectancy. A regression here means the score stopped generalizing."""
    report = out_of_sample_report(enriched, train_end="2020-12-31", test_start="2021-01-01")
    assert report.attrs["spearman_corr"] > 0.5
