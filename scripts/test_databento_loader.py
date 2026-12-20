"""Smoke test the loader against a single real trading day before running
the real multi-year pull. Costs about half a cent -- Databento prices
ohlcv-1m per row, so a tiny real request is close enough to free that it
serves the same purpose as a vendor sample file, while exercising the
actual download path this project will depend on.
"""

from __future__ import annotations

from pathlib import Path

import databento as db

from nqlab.data.databento_loader import (
    CONTINUOUS_STYPE,
    CONTINUOUS_SYMBOLS,
    RAW_DIR,
    download,
    get_client,
)

TEST_START = "2024-01-02"
TEST_END = "2024-01-03"
TEST_PATH = RAW_DIR / "_smoketest" / "NQ-c0-ohlcv1m-2024-01-02.dbn.zst"


def main() -> None:
    client = get_client()

    if TEST_PATH.exists():
        TEST_PATH.unlink()  # smoke test output only, safe to re-run

    cost = download(
        client, CONTINUOUS_SYMBOLS, CONTINUOUS_STYPE, TEST_START, TEST_END, TEST_PATH
    )
    print(f"Downloaded {TEST_PATH} for ${cost:.4f}")

    store = db.DBNStore.from_file(TEST_PATH)
    df = store.to_df()
    print(f"\n{len(df)} rows, columns: {list(df.columns)}")
    print(df.head())

    assert len(df) > 0, "smoke test pull returned no rows"
    assert "open" in df.columns and "close" in df.columns, "missing OHLC columns"
    print("\nLoader smoke test OK")


if __name__ == "__main__":
    main()
