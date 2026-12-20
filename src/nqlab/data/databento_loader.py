"""Databento GLBX.MDP3 loader: cost-gated downloads of NQ OHLCV-1m data.

Every real download is gated behind an explicit cost check against
MAX_SPEND_USD -- this module will refuse to spend more than that total
across a single call, and refuses to overwrite anything already in
data/raw (raw vendor files are never edited once saved, per CLAUDE.md).
"""

from __future__ import annotations

import os
from pathlib import Path

import databento as db
from dotenv import load_dotenv

DATASET = "GLBX.MDP3"
SCHEMA = "ohlcv-1m"

# Hard ceiling on what any single call in this module will spend, matching
# the user's stated budget (the $125 Databento signup credit). Not a
# per-request soft warning -- download() raises before calling the API
# if the estimated cost would exceed this.
MAX_SPEND_USD = 125.00

RAW_DIR = Path(__file__).resolve().parents[3] / "data" / "raw" / "databento"

# The two pulls the research platform needs, per CLAUDE.md: a
# volume-roll continuous series for indicators, and every individual
# contract for honest per-contract fill prices. Requested and stored
# separately -- never pooled into one file.
CONTINUOUS_SYMBOLS = ["NQ.c.0"]
CONTINUOUS_STYPE = "continuous"
INDIVIDUAL_SYMBOLS = ["NQ.FUT"]
INDIVIDUAL_STYPE = "parent"


def get_client() -> db.Historical:
    load_dotenv()
    key = os.environ.get("DATABENTO_API_KEY")
    if not key:
        raise RuntimeError(
            "DATABENTO_API_KEY is not set. Paste your key into .env first."
        )
    return db.Historical(key)


def estimate_cost(
    client: db.Historical,
    symbols: list[str],
    stype_in: str,
    start: str,
    end: str,
    schema: str = SCHEMA,
) -> float:
    return client.metadata.get_cost(
        dataset=DATASET,
        symbols=symbols,
        schema=schema,
        stype_in=stype_in,
        start=start,
        end=end,
    )


def download(
    client: db.Historical,
    symbols: list[str],
    stype_in: str,
    start: str,
    end: str,
    out_path: Path,
    schema: str = SCHEMA,
    max_spend_usd: float = MAX_SPEND_USD,
) -> float:
    """Download one OHLCV-1m request to `out_path` as DBN. Returns the
    actual cost charged. Refuses to run if the estimate exceeds
    `max_spend_usd`, or if `out_path` already exists.
    """
    if out_path.exists():
        raise FileExistsError(
            f"{out_path} already exists -- data/raw is never overwritten. "
            "Delete it manually first if you really want to re-pull."
        )

    cost = estimate_cost(client, symbols, stype_in, start, end, schema)
    if cost > max_spend_usd:
        raise RuntimeError(
            f"Estimated cost ${cost:.2f} exceeds the ${max_spend_usd:.2f} cap. "
            "Refusing to download. Narrow the date range or raise the cap "
            "explicitly if that's really intended."
        )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    client.timeseries.get_range(
        dataset=DATASET,
        symbols=symbols,
        schema=schema,
        stype_in=stype_in,
        start=start,
        end=end,
        path=out_path,
    )
    return cost
