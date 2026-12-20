"""Convert the raw DBN files into partitioned Parquet under data/processed.

Raw DBN in data/raw is never touched -- this reads it, writes flat staging
Parquet via the vendor SDK, then re-partitions with DuckDB and deletes the
staging files. Continuous is partitioned by year.

Individual contracts are partitioned by a disambiguated contract_label,
not the raw vendor symbol. CME reuses single-digit year codes every 10
years (e.g. "NQZ0" is both the Dec-2010 and Dec-2020 contract), so two
unrelated contracts collide under the same raw symbol across a 16-year
pull. contract_label resolves this using the true expiration date from
Databento's definition schema (e.g. "NQZ2010" vs "NQZ2020").
"""

from __future__ import annotations

import shutil
from pathlib import Path

import databento as db
import duckdb

RAW_DIR = Path(__file__).resolve().parent.parent / "data" / "raw" / "databento"
PROCESSED_DIR = Path(__file__).resolve().parent.parent / "data" / "processed" / "ohlcv_1m"
STAGING_DIR = PROCESSED_DIR / "_staging"

CONTINUOUS_RAW = RAW_DIR / "NQ-c0-ohlcv1m-2010-06-06-2026-08-06.dbn.zst"
INDIVIDUAL_RAW = RAW_DIR / "NQ-individual-ohlcv1m-2010-06-06-2026-08-06.dbn.zst"
DEFINITIONS_RAW = RAW_DIR / "NQ-definitions-2010-06-06-2026-08-06.dbn.zst"

COLUMNS = "ts_event, symbol, instrument_id, open, high, low, close, volume"

# 'parent' symbology returns calendar spreads (e.g. "NQM0-NQU0") alongside
# true outright monthly contracts. Spreads are not single-leg fill prices,
# so they're kept but tagged and partitioned separately rather than
# dropped -- raw data is never discarded, but callers should default to
# kind='outright'.
#
# Classification uses the definition schema's instrument_class (F/S), not
# the OHLCV file's own 'symbol' string -- for a couple of instrument_ids
# in this pull the OHLCV symbol mapping and the definitions raw_symbol
# disagreed on whether a hyphen belonged, so the OHLCV symbol alone isn't
# a reliable spread/outright signal. instrument_class is CME's own
# classification and is authoritative.


def _stage(raw_path: Path, staging_path: Path) -> None:
    store = db.DBNStore.from_file(raw_path)
    store.to_parquet(staging_path, price_type="float", pretty_ts=True, map_symbols=True)


def _stage_definitions(staging_path: Path) -> None:
    """One row per (instrument_id, identity) with the ts_recv the identity
    first appeared. A handful of instrument_ids get recycled by CME/
    Databento for a completely unrelated product after the original
    expires -- e.g. instrument_id 2563 was the spread NQH5-NQM5 (expired
    Mar 2015) and then, months later, the outright NQU6 (expired Sep
    2016). Collapsing to one row per instrument_id would silently pick
    whichever identity happened to sort first. Keeping one row per
    distinct identity and joining as-of the OHLCV bar's own timestamp
    (see main()) resolves each bar to whichever identity was actually
    active when it traded."""
    store = db.DBNStore.from_file(DEFINITIONS_RAW)
    df = store.to_df(pretty_ts=True).reset_index()
    df = (
        df[["instrument_id", "raw_symbol", "expiration", "instrument_class", "ts_recv"]]
        .groupby(["instrument_id", "raw_symbol", "expiration", "instrument_class"], as_index=False)
        ["ts_recv"].min()
    )
    df.to_parquet(staging_path, index=False)


def _partition(
    staging_path: Path,
    out_dir: Path,
    partition_by: str,
    select_sql: str,
    from_sql: str,
    order_by: str,
) -> None:
    if out_dir.exists():
        raise FileExistsError(f"{out_dir} already exists -- remove it first to reconvert.")
    con = duckdb.connect()
    con.execute("SET TimeZone='UTC'")
    con.execute(
        f"""
        COPY (
            SELECT {select_sql}
            FROM {from_sql}
            ORDER BY {order_by}
        )
        TO '{out_dir.as_posix()}'
        (FORMAT PARQUET, PARTITION_BY ({partition_by}), OVERWRITE_OR_IGNORE false)
        """
    )
    con.close()


def main() -> None:
    STAGING_DIR.mkdir(parents=True, exist_ok=True)

    print("Converting continuous series (NQ.c.0)...")
    continuous_staging = STAGING_DIR / "continuous.parquet"
    _stage(CONTINUOUS_RAW, continuous_staging)
    _partition(
        continuous_staging,
        PROCESSED_DIR / "continuous",
        "year",
        select_sql=f"{COLUMNS}, extract(year from ts_event) AS year",
        from_sql=f"read_parquet('{continuous_staging.as_posix()}')",
        order_by="symbol, ts_event",
    )
    print(f"  wrote {PROCESSED_DIR / 'continuous'}")

    print("Converting individual contracts...")
    individual_staging = STAGING_DIR / "individual.parquet"
    _stage(INDIVIDUAL_RAW, individual_staging)

    print("Converting definitions (for contract-year disambiguation)...")
    definitions_staging = STAGING_DIR / "definitions.parquet"
    _stage_definitions(definitions_staging)

    kind_expr = """
        CASE d.instrument_class
            WHEN 'F' THEN 'outright'
            WHEN 'S' THEN 'spread'
            ELSE 'other'
        END AS kind
    """
    contract_label_expr = """
        CASE
            WHEN d.instrument_class = 'F' THEN
                substr(d.raw_symbol, 1, 2) || substr(d.raw_symbol, 3, 1) || CAST(year(d.expiration) AS VARCHAR)
            ELSE
                d.raw_symbol || '_' || i.instrument_id
        END AS contract_label
    """
    select_sql = f"""
        i.ts_event, i.symbol AS ohlcv_symbol, i.instrument_id, i.open, i.high, i.low, i.close, i.volume,
        extract(year from i.ts_event) AS year,
        {kind_expr},
        d.raw_symbol AS vendor_raw_symbol,
        d.expiration,
        {contract_label_expr}
    """
    # ASOF join: for each OHLCV bar, resolve to the definition identity
    # active as of that bar's own timestamp (largest d.ts_recv <= i.ts_event
    # for the matching instrument_id), not just any row for that id.
    from_sql = f"""
        read_parquet('{individual_staging.as_posix()}') i
        ASOF LEFT JOIN read_parquet('{definitions_staging.as_posix()}') d
        ON i.instrument_id = d.instrument_id AND i.ts_event >= d.ts_recv
    """
    _partition(
        individual_staging,
        PROCESSED_DIR / "individual",
        "kind, contract_label, year",
        select_sql=select_sql,
        from_sql=from_sql,
        order_by="contract_label, ts_event",
    )
    print(f"  wrote {PROCESSED_DIR / 'individual'} (kind=outright|spread, keyed by contract_label)")

    shutil.rmtree(STAGING_DIR)
    print("\nConversion complete, staging files removed.")


if __name__ == "__main__":
    main()
