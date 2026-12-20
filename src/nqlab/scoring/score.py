"""Multi-factor setup score. Individually weak signals (see the Phase 4
exploration in CLAUDE.md -- no single factor is a strong standalone
filter) combined into one ranking, then validated separately by checking
whether expectancy actually tracks the score (see validate.py) -- never
assumed just because the factor directions look sensible.

Every factor contributes a value roughly in [-1, +1] before weighting,
so the weights in ScoreWeights are directly interpretable as "how much
this factor matters relative to the others," and are meant to be
hand-adjusted and re-run, not fit by an optimizer against this dataset
-- that would be a worse overfitting problem than the one the
exploration already flagged.

IMPORTANT: the directional constants below (ANCHOR_SCORE, TIER_DIRECTION,
DOW_SCORE) were read off the FULL 2010-2026 history during exploration,
which is in-sample for anything validated against that same history.
`validate.fit_directions()` refits the same three directions using only
a training window and is the version actually worth trusting -- see
that module.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

ANCHOR_SCORE = {"cash": 1.0, "macro": -1.0}

# Tier's effect flips sign by setup type: Tier 3 (big scheduled events)
# makes breakouts worse (more likely pure noise/overreaction) but makes
# fades better (more likely to have something real to reverse against).
TIER_DIRECTION = {"orb_breakout": -1.0, "orb_fade": 1.0}

# Best (least-bad) to worst by cash-anchor expectancy: Friday, Tuesday,
# Monday, Thursday, Wednesday. Applied uniformly across anchors/setups
# since the macro-only day-of-week signal was noisier -- deliberately
# not fit separately per anchor to keep this a small number of free
# choices relative to the data available.
DOW_SCORE = {
    "Friday": 1.0, "Tuesday": 0.5, "Monday": 0.0, "Thursday": -0.5, "Wednesday": -1.0,
}


@dataclass
class ScoreWeights:
    anchor: float = 1.0
    tier: float = 1.0
    or_width: float = 1.0
    dow: float = 0.5


def compute_score(
    trades: pd.DataFrame,
    weights: ScoreWeights = ScoreWeights(),
    anchor_score: dict | None = None,
    tier_direction: dict | None = None,
    dow_score: dict | None = None,
) -> pd.Series:
    anchor_score = anchor_score or ANCHOR_SCORE
    tier_direction = tier_direction or TIER_DIRECTION
    dow_score = dow_score or DOW_SCORE

    anchor_component = trades["anchor"].map(anchor_score).fillna(0.0)
    tier_dir = trades["setup"].map(tier_direction).fillna(0.0)
    tier_component = tier_dir * ((trades["tier"] - 1.5) / 1.5)
    or_width_component = (trades["or_width_pct"] - 0.5) * 2
    dow_component = trades["dow"].map(dow_score).fillna(0.0)

    return (
        weights.anchor * anchor_component
        + weights.tier * tier_component
        + weights.or_width * or_width_component
        + weights.dow * dow_component
    )
