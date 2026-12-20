"""The real, one-time OHLCV-1m pull: full GLBX.MDP3 history for NQ, both
the volume-roll continuous series and every individual contract.

Confirmed cost: $19.62 (continuous) + $26.44 (individual) = $46.06,
against a $125 cap -- checked live against the API before either
download starts, so this aborts if pricing has changed since the
estimate was last reviewed.

Run once. Refuses to overwrite an existing file in data/raw.
"""

from __future__ import annotations

from nqlab.data.databento_loader import (
    CONTINUOUS_STYPE,
    CONTINUOUS_SYMBOLS,
    INDIVIDUAL_STYPE,
    INDIVIDUAL_SYMBOLS,
    RAW_DIR,
    download,
    get_client,
)

START = "2010-06-06"
END = "2026-08-06"

CONTINUOUS_PATH = RAW_DIR / f"NQ-c0-ohlcv1m-{START}-{END}.dbn.zst"
INDIVIDUAL_PATH = RAW_DIR / f"NQ-individual-ohlcv1m-{START}-{END}.dbn.zst"


def main() -> None:
    client = get_client()

    print(f"Downloading continuous NQ.c.0 ohlcv-1m, {START} -> {END} ...")
    cost = download(
        client, CONTINUOUS_SYMBOLS, CONTINUOUS_STYPE, START, END, CONTINUOUS_PATH
    )
    print(f"  saved {CONTINUOUS_PATH} (${cost:.2f})")

    print(f"Downloading individual NQ contracts ohlcv-1m, {START} -> {END} ...")
    cost = download(
        client, INDIVIDUAL_SYMBOLS, INDIVIDUAL_STYPE, START, END, INDIVIDUAL_PATH
    )
    print(f"  saved {INDIVIDUAL_PATH} (${cost:.2f})")

    print("\nDownload complete.")


if __name__ == "__main__":
    main()
