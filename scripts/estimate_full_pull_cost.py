"""Print the cost of the real full-history OHLCV-1m pull without spending
anything. Run this before download_databento.py so the price is seen and
approved first.
"""

from __future__ import annotations

from nqlab.data.databento_loader import (
    CONTINUOUS_STYPE,
    CONTINUOUS_SYMBOLS,
    INDIVIDUAL_STYPE,
    INDIVIDUAL_SYMBOLS,
    MAX_SPEND_USD,
    estimate_cost,
    get_client,
)

START = "2010-06-06"
END = "2026-08-06"


def main() -> None:
    client = get_client()

    continuous_cost = estimate_cost(
        client, CONTINUOUS_SYMBOLS, CONTINUOUS_STYPE, START, END
    )
    individual_cost = estimate_cost(
        client, INDIVIDUAL_SYMBOLS, INDIVIDUAL_STYPE, START, END
    )
    total = continuous_cost + individual_cost

    print(f"Range: {START} -> {END}")
    print(f"Continuous (NQ.c.0):  ${continuous_cost:.2f}")
    print(f"Individual (NQ.FUT):  ${individual_cost:.2f}")
    print(f"Total:                ${total:.2f}")
    print(f"Cap:                  ${MAX_SPEND_USD:.2f}")

    if total > MAX_SPEND_USD:
        print("\nOVER CAP -- download_databento.py will refuse to run.")
    else:
        print(f"\nWithin cap, ${MAX_SPEND_USD - total:.2f} of headroom left.")


if __name__ == "__main__":
    main()
