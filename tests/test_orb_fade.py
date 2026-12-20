"""Regression tests for the ORB fade setup scanner
(src/nqlab/setups/orb_fade.py).

Run with: uv run --native-tls pytest tests/test_orb_fade.py -v
"""

from __future__ import annotations

import pandas as pd
import pytest

from nqlab.setups.orb import scan_orb
from nqlab.setups.orb_fade import scan_orb_fade

START = "2023-01-01"
END = "2023-12-31"


@pytest.fixture(scope="module")
def fades() -> pd.DataFrame:
    orb = scan_orb(START, END)
    return scan_orb_fade(START, END, orb_setups=orb)


def test_only_fired_breakouts_are_candidates(fades: pd.DataFrame) -> None:
    assert fades["initial_direction"].notna().all()


def test_fade_direction_always_opposite_of_initial(fades: pd.DataFrame) -> None:
    fired = fades.dropna(subset=["fade_direction"])
    assert (fired["fade_direction"] != fired["initial_direction"]).all()


def test_fade_after_initial(fades: pd.DataFrame) -> None:
    fired = fades.dropna(subset=["fade_ts"])
    assert (fired["fade_ts"] > fired["initial_ts"]).all()


def test_fade_price_consistent_with_or_levels(fades: pd.DataFrame) -> None:
    fired = fades.dropna(subset=["fade_direction"])
    to_short = fired[fired["fade_direction"] == "short"]
    to_long = fired[fired["fade_direction"] == "long"]
    assert (to_short["fade_price"] < to_short["or_low"]).all()
    assert (to_long["fade_price"] > to_long["or_high"]).all()


def test_macro_fades_more_than_cash(fades: pd.DataFrame) -> None:
    """Documents the finding: macro-anchor breakouts fail (fade) much
    more often than cash-anchor breakouts. A regression here would mean
    something changed in either scanner's logic."""
    rates = fades.groupby("anchor")["fade_direction"].apply(lambda s: s.notna().mean())
    assert rates["macro"] > rates["cash"]
