"""Prove the session config resolves anchors to UTC correctly across DST.

The 9:30 ET cash anchor must land on 13:30 UTC in July (EDT, UTC-4) and
14:30 UTC in December (EST, UTC-5). If this ever prints the same UTC time
for both dates, the DST handling is broken -- fix it before touching any
real market data.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from nqlab.config import SessionConfig

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "sessions.yaml"


def main() -> None:
    cfg = SessionConfig.from_yaml(CONFIG_PATH)
    cash = cfg.anchor("cash")

    july = cash.to_utc(date(2026, 7, 15), cfg.tz)
    december = cash.to_utc(date(2026, 12, 15), cfg.tz)

    print(f"cash anchor (09:30 ET) on {july.date()} (EDT) -> {july.strftime('%H:%M')} UTC")
    print(f"cash anchor (09:30 ET) on {december.date()} (EST) -> {december.strftime('%H:%M')} UTC")

    assert july.strftime("%H:%M") == "13:30", "July anchor should resolve to 13:30 UTC"
    assert december.strftime("%H:%M") == "14:30", "December anchor should resolve to 14:30 UTC"

    macro = cfg.anchor("macro")
    july_macro = macro.to_utc(date(2026, 7, 15), cfg.tz)
    december_macro = macro.to_utc(date(2026, 12, 15), cfg.tz)
    print(f"macro anchor (08:30 ET) on {july_macro.date()} (EDT) -> {july_macro.strftime('%H:%M')} UTC")
    print(f"macro anchor (08:30 ET) on {december_macro.date()} (EST) -> {december_macro.strftime('%H:%M')} UTC")

    print("\nDST handling OK")


if __name__ == "__main__":
    main()
