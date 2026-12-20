"""Render an ORB setup chart to a local, self-contained HTML file.

Usage: uv run --native-tls python scripts/view_orb.py 2024-04-10 macro
"""

from __future__ import annotations

import sys
from pathlib import Path

from nqlab.setups.orb import scan_orb
from nqlab.setups.orb_fade import scan_orb_fade
from nqlab.setups.viz import plot_orb_session

OUT_DIR = Path(__file__).resolve().parent.parent / "logs" / "charts"


def main() -> None:
    if len(sys.argv) != 3:
        print("usage: view_orb.py YYYY-MM-DD [macro|cash]")
        raise SystemExit(1)
    date_str, anchor = sys.argv[1], sys.argv[2]

    setups = scan_orb(date_str, date_str)
    fades = scan_orb_fade(date_str, date_str, orb_setups=setups)
    fig = plot_orb_session(setups, pd_date(date_str), anchor, fades=fades)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = OUT_DIR / f"orb_{date_str}_{anchor}.html"
    fig.write_html(out_path, include_plotlyjs=True)
    print(f"wrote {out_path}")


def pd_date(date_str: str):
    import datetime

    return datetime.date.fromisoformat(date_str)


if __name__ == "__main__":
    main()
