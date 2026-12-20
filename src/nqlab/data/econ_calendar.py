"""Tier 0-3 economic event calendar, per CLAUDE.md's "Key Decision:
Economic Event Tiering". Release SCHEDULES are public well in advance,
so the tier flag is a legitimate filter -- the release VALUE or
post-release direction must never feed a rule, and this module never
touches either.

Sources:
- CPI, NFP, PCE, PPI, Retail Sales, GDP, JOLTS, Jobless Claims, Durable
  Goods: FRED's release calendar API (needs FRED_API_KEY in .env).
- FOMC decision days: NOT on FRED (release_id 101 "FOMC Press Release"
  turned out to return ~365 dates/year -- a press archive, not meeting
  days). Compiled instead from the Fed's own published calendar
  (federalreserve.gov/monetarypolicy/fomccalendars.htm and the
  fomchistorical{year}.htm archive pages), by hand, 2026-08-07. One
  correction to the fetched 2020 page: the emergency 50bp cut was
  2020-03-03, not 2020-03-02 as that page's summary implied --
  well-established public record.
- ISM Manufacturing: not in FRED's release catalog at all (private ISM
  data). Computed instead as the 1st US business day of each month,
  which is ISM's actual publication rule -- deterministic, no external
  source needed.
"""

from __future__ import annotations

import os
import urllib.request
import json
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv
from pandas.tseries.holiday import USFederalHolidayCalendar

FRED_RELEASE_IDS = {
    "CPI": 10,
    "NFP": 50,
    "PCE": 54,
    "PPI": 46,
    "RetailSales": 9,
    "GDP": 53,
    "JOLTS": 192,
    "JoblessClaims": 180,
    "DurableGoods": 95,
}

TIER = {
    "FOMC": 3, "CPI": 3, "NFP": 3, "PCE": 3,
    "PPI": 2, "RetailSales": 2, "GDP": 2, "ISM": 2, "JOLTS": 2,
    "JoblessClaims": 1, "DurableGoods": 1,
}

# Second day of every FOMC meeting (the policy decision/statement day),
# 2010 through the announced 2027 schedule. See module docstring for
# sourcing and the one manual correction.
FOMC_DECISION_DATES = [
    "2010-01-27", "2010-03-16", "2010-04-28", "2010-06-23", "2010-08-10",
    "2010-09-21", "2010-11-03", "2010-12-14",
    "2011-01-26", "2011-03-15", "2011-04-27", "2011-06-22", "2011-08-09",
    "2011-09-21", "2011-11-02", "2011-12-13",
    "2012-01-25", "2012-03-13", "2012-04-25", "2012-06-20", "2012-08-01",
    "2012-09-13", "2012-10-24", "2012-12-12",
    "2013-01-30", "2013-03-20", "2013-05-01", "2013-06-19", "2013-07-31",
    "2013-09-18", "2013-10-30", "2013-12-18",
    "2014-01-29", "2014-03-19", "2014-04-30", "2014-06-18", "2014-07-30",
    "2014-09-17", "2014-10-29", "2014-12-17",
    "2015-01-28", "2015-03-18", "2015-04-29", "2015-06-17", "2015-07-29",
    "2015-09-17", "2015-10-28", "2015-12-16",
    "2016-01-27", "2016-03-16", "2016-04-27", "2016-06-15", "2016-07-27",
    "2016-09-21", "2016-11-02", "2016-12-14",
    "2017-02-01", "2017-03-15", "2017-05-03", "2017-06-14", "2017-07-26",
    "2017-09-20", "2017-11-01", "2017-12-13",
    "2018-01-31", "2018-03-21", "2018-05-02", "2018-06-13", "2018-08-01",
    "2018-09-26", "2018-11-08", "2018-12-19",
    "2019-01-30", "2019-03-20", "2019-05-01", "2019-06-19", "2019-07-31",
    "2019-09-18", "2019-10-30", "2019-12-11",
    "2020-01-29", "2020-03-03", "2020-03-15", "2020-04-29", "2020-06-10",
    "2020-07-29", "2020-09-16", "2020-11-05", "2020-12-16",
    "2021-01-27", "2021-03-17", "2021-04-28", "2021-06-16", "2021-07-28",
    "2021-09-22", "2021-11-03", "2021-12-15",
    "2022-01-26", "2022-03-16", "2022-05-04", "2022-06-15", "2022-07-27",
    "2022-09-21", "2022-11-02", "2022-12-14",
    "2023-02-01", "2023-03-22", "2023-05-03", "2023-06-14", "2023-07-26",
    "2023-09-20", "2023-11-01", "2023-12-13",
    "2024-01-31", "2024-03-20", "2024-05-01", "2024-06-12", "2024-07-31",
    "2024-09-18", "2024-11-07", "2024-12-18",
    "2025-01-29", "2025-03-19", "2025-05-07", "2025-06-18", "2025-07-30",
    "2025-09-17", "2025-10-29", "2025-12-10",
    "2026-01-28", "2026-03-18", "2026-04-29", "2026-06-17", "2026-07-29",
    "2026-09-16", "2026-10-28", "2026-12-09",
    "2027-01-27", "2027-03-17", "2027-04-28", "2027-06-09", "2027-07-28",
    "2027-09-15", "2027-10-27", "2027-12-08",
]

PROCESSED_DIR = Path(__file__).resolve().parents[3] / "data" / "processed"


def fetch_fred_release_dates(release_id: int, start: str, end: str) -> list[str]:
    load_dotenv()
    key = os.environ.get("FRED_API_KEY")
    if not key:
        raise RuntimeError("FRED_API_KEY is not set. Paste your key into .env first.")
    url = (
        "https://api.stlouisfed.org/fred/release/dates"
        f"?release_id={release_id}&realtime_start={start}&realtime_end={end}"
        f"&file_type=json&api_key={key}"
    )
    with urllib.request.urlopen(url) as r:
        data = json.load(r)
    return [d["date"] for d in data["release_dates"]]


def ism_manufacturing_dates(start: str, end: str) -> list[str]:
    """ISM Manufacturing PMI publishes on the 1st US business day of each
    month -- deterministic, not sourced from an external calendar."""
    months = pd.date_range(start, end, freq="MS")
    holidays = USFederalHolidayCalendar().holidays(start=start, end=end)
    bday = pd.tseries.offsets.CustomBusinessDay(holidays=holidays)
    dates = [bday.rollforward(m) for m in months]
    return [d.strftime("%Y-%m-%d") for d in dates]


def build_tier_calendar(start: str, end: str) -> pd.DataFrame:
    events: dict[str, set[str]] = {}

    def add(name: str, dates: list[str]) -> None:
        for d in dates:
            if start <= d <= end:
                events.setdefault(d, set()).add(name)

    for name, release_id in FRED_RELEASE_IDS.items():
        add(name, fetch_fred_release_dates(release_id, start, end))
    add("FOMC", FOMC_DECISION_DATES)
    add("ISM", ism_manufacturing_dates(start, end))

    rows = [
        {"date": d, "tier": max(TIER[e] for e in evs), "releases": sorted(evs)}
        for d, evs in events.items()
    ]
    df = pd.DataFrame(rows).sort_values("date").reset_index(drop=True)
    df["date"] = pd.to_datetime(df["date"]).dt.date
    return df


def build_and_save(start: str, end: str) -> pd.DataFrame:
    df = build_tier_calendar(start, end)
    out = PROCESSED_DIR / "econ_calendar.parquet"
    df.to_parquet(out, index=False)
    return df
