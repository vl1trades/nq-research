# NQ Research

A Python research platform for testing trading ideas on NQ (E-mini Nasdaq-100 futures) around the New York morning session. It uses 16 years of 1-minute price data, from June 2010 to August 2026.

The question behind it: do common opening-range setups have a real edge once you test them properly? **So far, the answer is no.** Every setup I tested lost money on average after costs.

## What I worked on

1. **Data.** A pipeline that downloads, cleans and stores the price history. It handles daylight saving time, contract rolls and gaps in the vendor's data.
2. **Setup detection.** Scanners for opening range breakouts and failed breakouts ("fades"), run separately for the 8:30 and 9:30 ET opens.
3. **Backtesting.** A trade simulator with stops, targets, slippage and commission.
4. **Scoring.** A score that ranks trades by event risk, range width, weekday and session.
5. **Automation (in progress).** Safety limits, a kill switch and an audit log. There is no code that places orders yet, and the plan is paper trading only.

I built this with help from Claude, Anthropic's AI assistant.

## What I found

- **No raw edge.** All 24 stop and target combinations had negative expectancy over the full period.
- **The two opens behave differently.** Breakouts from the 8:30 range fully reversed 79.8% of the time, against 52.4% for the 9:30 range.
- **The score ranks trades, but not into profit.** With its directions fitted on 2010–2020 and tested on 2021–2026, average results improved from -0.154R in the lowest fifth to -0.039R in the highest. No group made money.
- **Vendor data needs checking.** Contract codes repeat every 10 years and instrument IDs get reused, so both had to be corrected.

## Tech

Python, Polars, DuckDB, Parquet, Plotly, pytest and [uv](https://docs.astral.sh/uv/). Price data comes from Databento, and the economic calendar mostly from FRED.

## Run it

```bash
uv sync
```

Create a `.env` file with your own keys:

```
DATABENTO_API_KEY=your-key
FRED_API_KEY=your-key
```

**The price data is not included**, because it is paid vendor data and too large for GitHub. The reports and most of the tests need it. `scripts/estimate_full_pull_cost.py` shows the price of a download before you spend anything.

With the data in place:

```bash
uv run python scripts/run_backtest.py
uv run python scripts/run_scoring.py
uv run pytest
```

## Project layout

| Path | What's in it |
|---|---|
| `src/nqlab/` | The library: data, setups, backtest, scoring and broker safety |
| `scripts/` | Commands for downloading, converting and reporting |
| `config/` | Session times |
| `tests/` | 48 automated tests |

Detailed notes on each phase are in [CLAUDE.md](CLAUDE.md).

This is a research project, not financial advice.
