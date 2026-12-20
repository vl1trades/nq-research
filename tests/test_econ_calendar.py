"""Regression tests for the Tier 0-3 economic event calendar
(src/nqlab/data/econ_calendar.py).

Run with: uv run --native-tls pytest tests/test_econ_calendar.py -v
"""

from __future__ import annotations

import pandas as pd
import pytest

from nqlab.data.econ_calendar import FOMC_DECISION_DATES, build_tier_calendar

START = "2024-01-01"
END = "2024-12-31"


@pytest.fixture(scope="module")
def calendar() -> pd.DataFrame:
    return build_tier_calendar(START, END)


def test_tier_only_takes_valid_values(calendar: pd.DataFrame) -> None:
    assert set(calendar["tier"].unique()) <= {1, 2, 3}


def test_known_dates_present_and_correctly_tiered(calendar: pd.DataFrame) -> None:
    by_date = calendar.set_index("date")["tier"]
    known = {
        "2024-01-31": 3,  # FOMC
        "2024-01-05": 3,  # NFP
        "2024-02-13": 3,  # CPI
        "2024-01-12": 2,  # PPI
        "2024-01-17": 2,  # Retail Sales
    }
    for date_str, expected_tier in known.items():
        d = pd.Timestamp(date_str).date()
        assert d in by_date.index, f"{date_str} missing from calendar"
        assert by_date.loc[d] == expected_tier, f"{date_str} expected tier {expected_tier}"


def test_fomc_count_per_year_is_eight_or_nine() -> None:
    """8 regularly scheduled meetings/year, occasionally 9 in a crisis
    year with an emergency meeting (2020)."""
    years = pd.to_datetime(FOMC_DECISION_DATES).year
    counts = pd.Series(years).value_counts()
    # exclude 2027 (partial forward schedule) and any partial pull-boundary year
    for year, count in counts.items():
        if 2011 <= year <= 2026:
            assert 8 <= count <= 9, f"{year} has {count} FOMC dates"


def test_ism_is_first_business_day_of_month() -> None:
    calendar_full = build_tier_calendar(START, END)
    ism_dates = calendar_full[calendar_full["releases"].apply(lambda r: "ISM" in r)]["date"]
    for d in ism_dates:
        assert pd.Timestamp(d).day <= 3, f"{d} isn't in the first few days of its month"
