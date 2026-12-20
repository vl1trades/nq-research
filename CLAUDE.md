# NQ Futures Research Platform

## Role
Acting as coding mentor and project architect for a systematic research
platform trading NQ futures around the New York morning session.
Work step by step. Explain reasoning before writing code. Confirm each
phase with the user before moving to the next one.

## End Goal
Five phases:
1. Data infrastructure
2. Setup detection
3. Backtesting engine
4. Trade scoring
5. Broker automation

## Architectural Rules (non-negotiable)
- No strategy logic lives in notebooks
- Raw vendor files are never edited
- All reprocessing reads from local disk copies, never re-downloads
- DST-safe timezone handling via ZoneInfo, not hardcoded UTC offsets

## Key Decision: Two Session Anchors, Modeled Separately
- 8:30 ET macro anchor — scheduled economic data releases, cash index
  still closed, volatility arrives in a burst
- 9:30 ET cash anchor — equity open, auction dynamics, gap resolution
These get separate opening ranges and separate setup tags. Never pooled.

## Key Decision: Economic Event Tiering
Tier 0-3 flag per session date, sourced free from the FRED release
calendar API and the Federal Reserve FOMC schedule.
- Tier 3: CPI, NFP (Employment Situation), FOMC decision day, PCE
- Tier 2: PPI, Retail Sales, GDP, ISM Manufacturing, JOLTS
- Tier 1: Jobless Claims, Durable Goods, other scheduled 8:30 releases
- Tier 0: no scheduled release
Rule: release schedules are public in advance, so the tier flag is a
legitimate filter. The release VALUE or post-release direction must
never feed a rule. Built after price data lands, not before.

## Key Decision: Data Vendor
Databento, GLBX.MDP3 dataset, NQ (E-mini Nasdaq-100 Futures).
Coverage starts 2010-06-06 UTC on this platform, well past the 5 year
minimum.
- New account gave $125 free credit, applies to historical data
- Build and test the full pipeline against Databento's free SAMPLE
  data first (no cost)
- Run the real 5+ year OHLCV-1m pull ONCE, only after calling the
  cost estimate endpoint and confirming the price
- Pull the continuous symbol (volume-roll, e.g. NQ.c.0) AND individual
  contracts separately — continuous for indicators, individual
  contracts for honest per-contract fill prices
- Back-adjustment for rolls computed in our own code, not trusted
  from the vendor as a black box
- FirstRate Data ($99.95/yr) considered as a paid backup, dropped
  once the free credit route was confirmed sufficient

## Key Decision: Contract Rolls
- Roll trigger: volume crossover (front contract loses volume
  leadership for two straight sessions)
- Store BOTH raw per-contract series and a back-adjusted continuous
  series — never only the adjusted one
- Skip new trade entries on roll day, volume splits across contracts

## Tech Stack
Python 3.12 (running on system 3.14.3, see environment note below), uv,
Polars (ETL), DuckDB (query layer over Parquet), Pydantic + PyYAML
(config), pandas-market-calendars (CME holidays), Plotly (charts),
pytest (data quality tests), databento (vendor client), python-dotenv
(API key loading), pytz (required by duckdb's Python client for
tz-aware timestamp conversion, not used directly in our code)

## Folder Structure
nq-research/
  pyproject.toml
  CLAUDE.md
  .env                  DATABENTO_API_KEY, FRED_API_KEY, gitignored;
                         IBKR paper credentials go here too once ready
  config/
    sessions.yaml       session windows, anchors, in NY local time
  data/
    raw/                vendor downloads, never edited
    processed/          partitioned Parquet + backtest/scoring outputs
  src/nqlab/
    config.py           SessionConfig loader, DST-safe
    data/
      databento_loader.py   cost-gated download/estimate, MAX_SPEND_USD guard
      quality.py             OHLC sanity + session-continuity checks
      rolls.py                volume-crossover roll detection + ratio
                               back-adjustment (our own, not vendor's)
      econ_calendar.py        Tier 0-3 event calendar (FRED + FOMC + ISM)
    setups/
      orb.py             Opening Range Breakout scanner
      orb_fade.py         failed-breakout/fade scanner (built on orb.py)
      viz.py               Plotly chart per setup instance
    backtest/
      engine.py           trade simulation (stop/target/time-stop), sweep_targets()
      metrics.py           win rate, expectancy, drawdown, Sharpe
    scoring/
      features.py         joins tier/OR-width/day-of-week onto trades
      score.py              multi-factor ScoreWeights + compute_score()
      validate.py            quintile_report(), out-of-sample fit/test split
    broker/                Phase 5, IBKR paper trading (in progress)
      safety.py              SafetyGate, kill switch, position/loss/trade
                              limits -- built before any order code exists
      audit_log.py            JSONL log of every order/fill/decision
  scripts/
    check_sessions.py           DST verification script
    estimate_full_pull_cost.py  prints cost without spending
    test_databento_loader.py    $0.005 smoke test of the loader path
    download_databento.py       the real one-time pull (already run)
    convert_to_parquet.py       DBN -> partitioned Parquet, with the
                                 contract-year disambiguation described
                                 below
    build_continuous.py         roll schedule + our own back-adjusted
                                 continuous series
    view_orb.py                  renders an ORB(+fade) chart to local HTML
    run_backtest.py               full 4-combo backtest report
    run_sweep_report.py            24-combo stop/target sweep report
    run_scoring.py                  scoring report, in-sample + out-of-sample
  tests/
    test_data_quality.py   OHLC sanity, gap/continuity regression tests
    test_rolls.py           roll schedule + back-adjustment regression
    test_econ_calendar.py    tier calendar regression tests
    test_setups_orb.py        ORB scanner regression tests
    test_orb_fade.py            ORB fade scanner regression tests
    test_backtest.py             trade simulation regression tests
    test_scoring.py                scoring regression tests
    test_safety.py                  safety gate regression tests
  logs/
    trading/               JSONL audit log, one file per UTC date
    KILL_SWITCH             presence = all new orders blocked (gitignored,
                             file-based so it survives a process restart)

## Current State — Phase 1, Step 1.1 COMPLETE
Done:
- Folder created, uv project initialized (src/nqlab layout)
- pyproject.toml written with full dependency list
- `uv sync` completed — 48 packages installed into .venv
- .env created (DATABENTO_API_KEY placeholder — needs the real key
  pasted in before 1.2), gitignored
- config/sessions.yaml written (windows + two anchors: macro, cash)
- src/nqlab/config.py written (Anchor, Window, SessionConfig —
  resolves local NY time to UTC per-date via ZoneInfo)
- scripts/check_sessions.py written and run — verified:
  - 09:30 ET on 2026-07-15 (EDT) -> 13:30 UTC
  - 09:30 ET on 2026-12-15 (EST) -> 14:30 UTC
  - 08:30 ET macro anchor confirmed correct both sides of DST too
- DST handling confirmed correct before any real market data touched

### Environment note
This machine's network does TLS interception (VPN/AV) that `uv`'s
bundled cert store doesn't trust — plain `uv sync` / `uv add` fails
with "invalid peer certificate: UnknownIssuer". Fix: pass
`--native-tls` (uses the Windows cert store instead). Also pinned to
the system Python 3.14.3 install rather than 3.12, since `uv`
couldn't download a standalone 3.12 through the same interception —
requires-python is ">=3.12" with no upper bound. Use
`uv sync --native-tls` / `uv add --native-tls <pkg>` for all future
dependency changes in this project.

## Current State — Phase 1, Step 1.2 COMPLETE
Full history pulled: 2010-06-06 -> 2026-08-06, real cost $46.11 total
($19.62 continuous + $26.44 individual + $0.05 definitions), against
the user's $125 cap. ~$79 credit still unused.

data/raw/databento/ (DBN, never touched again):
- NQ-c0-ohlcv1m-2010-06-06-2026-08-06.dbn.zst — continuous, volume-roll
- NQ-individual-ohlcv1m-2010-06-06-2026-08-06.dbn.zst — every NQ.FUT
  instrument (parent symbology): outrights AND calendar spreads
- NQ-definitions-2010-06-06-2026-08-06.dbn.zst — instrument metadata
  (raw_symbol, expiration, instrument_class), used only to disambiguate
  the individual-contracts file, not itself a price series

data/processed/ohlcv_1m/ (hive-partitioned Parquet, DuckDB-queryable):
- continuous/year=YYYY/ — 5,374,396 rows, one row per column set:
  ts_event, symbol, instrument_id, open, high, low, close, volume, year
- individual/kind={outright,spread}/contract_label=.../year=YYYY/ —
  7,241,735 rows total (6,706,570 outright / 535,165 spread), columns:
  ts_event, ohlcv_symbol, instrument_id, open, high, low, close, volume,
  year, kind, vendor_raw_symbol, expiration, contract_label
- Default to kind='outright' for anything that wants single-leg fill
  prices. contract_label is the reliable per-contract key — not
  ohlcv_symbol or instrument_id alone, see below.

### Three vendor data-integrity bugs found and fixed during conversion
Found by cross-checking row counts and contract lists after the first
conversion pass looked plausible but wasn't — worth knowing about
before writing any code that trusts "symbol" or "instrument_id" at
face value from this vendor.
1. **CME's single-digit year code repeats every 10 years.** "NQZ0" is
   literally both the Dec-2010 and Dec-2020 contract in the raw OHLCV
   symbol field. A 16-year pull crosses that wrap for every quarterly
   month. Fix: pulled the `definition` schema ($0.05) for real
   expiration dates and built contract_label from month-code +
   4-digit expiration year (e.g. "NQZ2010" vs "NQZ2020").
2. **The OHLCV file's own symbol field isn't always trustworthy for
   spread-vs-outright classification.** For 2 instrument_ids, the
   OHLCV-reported symbol and the definition schema's raw_symbol
   disagreed on whether a hyphen belonged. Fix: classification now
   uses `instrument_class` (CME's own F/outright vs S/spread flag)
   from the definition join, never a hyphen-in-string guess.
3. **instrument_id itself gets recycled for an unrelated product**
   after the original contract expires — 2 of 345 instrument_ids in
   this pull had this. instrument_id 2563 was the spread "NQH5-NQM5"
   (expired Mar 2015), then months later became the outright "NQU6"
   (expired Sep 2016) — same numeric ID, two unrelated instruments.
   Fix: convert_to_parquet.py does an ASOF join (each OHLCV bar
   resolves to the definition row valid as of that bar's own
   timestamp), not a static instrument_id -> identity lookup.

None of these were assumptions going in — they were only found by
querying the actual downloaded data. Worth a similar cross-check
after any future re-pull or vendor schema change.

## Current State — Phase 1, Step 1.3 COMPLETE (data quality + rolls)
Data quality pass, `tests/test_data_quality.py` (4 tests, all passing):
- OHLC sanity: zero violations across both continuous and outright
  series (12M+ rows) — high/low/price/volume invariants all hold
- Session continuity checked against the CME_Equity calendar
  (pandas_market_calendars), joined by real session boundaries
  (market_open/market_close span midnight UTC), not naive calendar date
- **6 sessions are confirmed genuine vendor outages** — zero bars in
  continuous AND in the underlying front-month outright, so it's a real
  hole in Databento's capture, not a continuous-roll artifact:
  2014-06-12, 2014-06-13, 2014-09-23, 2014-09-24, 2014-09-25, 2014-12-31.
  Decision: flagged (`KNOWN_MISSING_SESSIONS` in `quality.py`), not
  excluded — there's nothing to drop, the rows simply don't exist, and
  future phases should treat these dates as "no data available", not
  "setup didn't fire".
- ~21 other Databento-flagged "degraded" days turned out to be non-issues
  on inspection: Sunday reopens, US holiday closures, NQ's normal
  session-shortening on quarterly expiration day, and holiday-week thin
  trading (day after Thanksgiving/Christmas/New Year, Good Friday). All
  named explicitly in `quality.py` rather than silently assumed.
- Two lessons here apply broadly: (1) pandas_market_calendars'
  CME_Equity template lists some US holidays as nominal short sessions
  even though NQ doesn't trade at all — don't trust it for full-closure
  detection without checking actual bar counts. (2) Databento's own
  "degraded" flag doesn't reliably indicate a visible problem at the
  1-minute OHLCV level — always cross-check against real bar counts
  before acting on a vendor quality flag.

Roll detection + back-adjustment, `tests/test_rolls.py` (6 tests, all
passing), computed in our own code per the Key Decision above (not
trusted from the vendor's NQ.c.0):
- `src/nqlab/data/rolls.py`: volume-crossover roll detection (front
  contract rolls once a challenger out-volumes it for 2 straight
  sessions) + ratio (multiplicative) back-adjustment
- 65 rolls detected across the 16-year pull, landing 4-6 trading days
  before each contract's expiration — validated as a clean, strictly
  sequential H→M→U→Z chain (no skips, no reversals), which the
  crossover algorithm doesn't enforce, so this is a real correctness
  check, not a tautology
- Roll ratios are all within 1.4% of 1.0, consistent with NQ's small
  cost-of-carry basis — sign pattern even tracks real rate history
  (mostly <1 during 2010s near-zero-rate era, >1 after 2022 rate hikes)
- Back-adjustment ratio priced from both contracts' close at the *same*
  bar (last bar before the roll), not from mismatched sessions — an
  earlier version of this bug would have picked up real price movement
  between two different days and baked it into the adjustment ratio
- Verified continuous (no discontinuity) across all 65 roll boundaries
  individually, not just spot-checked ones: max residual jump 0.12%,
  and it's a stitching artifact (~1 min lag to the anchor bar), not
  adjustment error
- Output: `data/processed/rolls.parquet` (the schedule, with ratios) and
  `data/processed/ohlcv_1m/continuous_ours/year=YYYY/` (unadjusted +
  back-adjusted columns side by side: open/high/low/close vs
  adj_open/adj_high/adj_low/adj_close). The vendor's own
  `continuous/` (NQ.c.0) and `individual/` (per-contract raw) are
  untouched — the adjusted series is additive, never a replacement.

## Phase 1 (Data Infrastructure) — COMPLETE
All of Phase 1's original scope is done: environment, 16-year 1-minute
history with overnight sessions, DST-safe NY session/anchor handling,
contract rolls with back-adjustment computed in-house, fast Parquet
storage, and a data quality pass with regression tests. 10 pytest tests
passing across `test_data_quality.py` and `test_rolls.py`.

## Current State — Phase 2, Setup 1 (Opening Range Breakout) COMPLETE
User asked me to recommend and lead Phase 2 rather than spec their own
rules first, so the setup choice below is my recommendation (flagged as
such), not a pre-existing trading rule.

**Setup: Opening Range Breakout (ORB), off both anchors, tagged
separately (`macro_orb` / `cash_orb`, never pooled).**
- OR = high/low of price during the anchor's 15-minute window
  (`macro_opening_range` 08:30-08:45 ET / `cash_opening_range`
  09:30-09:45 ET, already in config/sessions.yaml — no new config
  needed)
- Breakout = first subsequent bar to trade through the OR high (long)
  or OR low (short) — trade-through (high/low), not close-through, so
  every occurrence gets flagged; a close-confirmed variant is a filter
  to add later, not baked into detection
- First occurrence only per session per anchor
- Search window capped at 16:00 ET (RTH close) — scopes the setup to
  "the NY morning session" rather than an arbitrary hold duration
- Detected on the *unadjusted* (real front-contract) prices in
  `continuous_ours`, deliberately not the back-adjusted columns — those
  are for cross-roll return continuity, not for locating the real price
  level a setup fired at

`src/nqlab/setups/orb.py`:
- `load_price_data()`, `trading_dates()` (reuses `quality.py`'s known
  gap/holiday sets so the scanner doesn't choke on or misinterpret the
  6 known-missing sessions), `scan_orb(start, end)`
- Full 2010-06-06 to 2026-08-06 scan: 10.8s, 8,312 setup rows (4,159
  macro + 4,153 cash — matches ~4,160 real trading sessions almost
  exactly). Breakout rate 99.87% (11 no-breakout sessions, all
  explained on inspection: Good Friday/MLK/Memorial Day partial
  sessions, the known 2020-02-28 thin session, one CPI-shock day where
  the OR itself was already wide). Long/short split 4,173/4,128 — no
  directional bias in the logic.
- Output: `data/processed/setups_orb.parquet`
- `tests/test_setups_orb.py` (6 tests, all passing): OR high > low,
  breakout only after OR window, breakout price consistent with
  direction, long/short not skewed, DST shifts the anchor UTC hour
  correctly (same style of check as `check_sessions.py`)

`src/nqlab/setups/viz.py` + `scripts/view_orb.py`: Plotly chart per
setup (candlesticks, shaded OR box, breakout marker), NY-local x-axis.
Writes a self-contained local HTML file to `logs/charts/` (usage:
`uv run --native-tls python scripts/view_orb.py YYYY-MM-DD [macro|cash]`).

## Current State — Tier 0-3 Economic Event Calendar COMPLETE
`FRED_API_KEY` added to `.env` (free signup, user obtained it
2026-08-07). `src/nqlab/data/econ_calendar.py`:
- CPI/NFP/PCE/PPI/RetailSales/GDP/JOLTS/JoblessClaims/DurableGoods: from
  FRED's release calendar API (`fred/release/dates`, one release_id per
  series, found by searching `fred/releases`)
- **FOMC decision days are NOT sourced from FRED** — release_id 101
  ("FOMC Press Release") turned out to return ~365 dates/year (a press
  archive, not meeting days, discovered by sanity-checking the count).
  Sourced instead from the Fed's own published calendar
  (federalreserve.gov/monetarypolicy/fomccalendars.htm +
  fomchistorical{year}.htm archives), compiled by hand into
  `FOMC_DECISION_DATES` (2010-2027). One manual correction: the 2020
  emergency 50bp cut is 2020-03-03, not 2020-03-02 as the archive page
  implied — well-established public record.
- **ISM Manufacturing is not in FRED's release catalog at all**
  (private ISM data, not government). Computed instead as the 1st US
  business day of each month — ISM's actual publication rule, so no
  external source is needed and it can't go stale.
- `build_tier_calendar()`: tier = max tier of whatever fired that date.
  Full 2010-06-06 to 2026-08-06 calendar: 2,239 event days — 711 Tier 3
  (≈44/yr: 12 CPI + 12 NFP + 12 PCE + 8 FOMC, exact match), 823 Tier 2,
  705 Tier 1. Saved to `data/processed/econ_calendar.parquet`.
- `tests/test_econ_calendar.py` (4 tests, all passing)

**First real finding from joining tier data to the ORB setups**: the
macro-anchor opening range widens cleanly with tier (median 8.00 pts at
Tier 0 -> 17.75 pts at Tier 3, more than 2x) — the 8:30 anchor visibly
captures scheduled-release volatility, as designed. The cash anchor
shows no such clean pattern (25.50 -> 23.50 -> 30.25 -> 27.50, not
monotonic) — by 9:30 ET, an hour after most 8:30 releases, the initial
volatility burst has already been partly absorbed into price before the
cash OR window even starts. This is a concrete, data-backed validation
of the original "two anchors, modeled separately, never pooled"
decision — they genuinely relate to scheduled-event volatility
differently. Tier is a natural scoring input for macro-anchor ORB in
Phase 4; less obviously useful for cash-anchor ORB as-is.

## Current State — Setup 2, ORB Fade (failed breakout) COMPLETE
`src/nqlab/setups/orb_fade.py`. Built on top of the ORB scan (setup 1)
rather than re-deriving the opening range from scratch -- same OR, same
anchors, same 16:00 ET search cutoff.

**Rule:** precondition is an ORB breakout already fired. Fade trigger =
after that breakout, the first subsequent bar to trade through the
*opposite* OR level (a full range reversal, not just drifting back
inside the range -- a stronger, less noise-prone signal). fade_direction
is always the opposite of the initial breakout direction.

- Full 2010-06-06 to 2026-08-06 scan: 40s, 8,301 candidate rows (one per
  fired ORB breakout). Output: `data/processed/setups_orb_fade.parquet`
- `tests/test_orb_fade.py` (5 tests, all passing), including a
  regression guard on the finding below (`test_macro_fades_more_than_cash`)
- 25 pytest tests total passing across the whole project

**Second real finding**: macro-anchor breakouts fail (fully reverse)
**79.8%** of the time; cash-anchor breakouts fail only **52.4%** of the
time (close to a coin flip). Macro-anchor ORB looks like it's mostly
catching a knee-jerk spike that gets faded once the market digests the
8:30 release, not a genuine directional move -- worth treating as
"probably fade this" rather than "probably follow this" in Phase 4
scoring. Cash-anchor ORB looks more like a real directional signal.
Another concrete data point for why the two anchors were right to model
separately.

`src/nqlab/setups/viz.py` / `scripts/view_orb.py` updated to overlay
both the initial breakout (star) and the fade reversal (x), if any, on
the same chart -- pass `fades=` to `plot_orb_session()`.

Phase 2 is functionally complete: both setups detected, tested,
viewable, and tier-taggable.

## Phase 3 (Backtesting Engine) — first pass COMPLETE
User said "whatever you recommend" for Phase 3, so the trade rule below
is my recommendation (explicitly flagged as a default, not a confirmed
trading rule) — see the conversation for full reasoning before changing
it.

`src/nqlab/backtest/engine.py`: custom event-driven simulation (not
vectorbt — each setup instance already has a well-defined entry bar, so
this reuses the same "scan forward for a price level" pattern as
orb.py/orb_fade.py rather than adding a new dependency).

**Trade rule** (default, not yet validated as *the* rule to trade):
- ORB breakout trades: stop = opposite OR level, target = 2R
- ORB fade trades: stop = the initial (failed) breakout's own price
  (if price re-exceeds it, the fade thesis is invalidated), target = 2R
- Time-stop 16:00 ET (same cutoff as detection); same-bar stop+target
  ambiguity resolved as stop-first (conservative)
- Costs: 1 tick (0.25pt) slippage/side, $2.50/side commission — round,
  conservative placeholders. **Adjust once you have a real broker.**

`src/nqlab/backtest/metrics.py`: win rate, expectancy (R and $), max
drawdown, Sharpe (trade-level R-multiples, annualized at 252/yr — valid
per setup x anchor slice since each fires at most once/session; would
overstate if slices are combined).

**Full 2010-06-06 to 2026-08-06 result, all 4 setup x anchor
combinations, `scripts/run_backtest.py`:**
- All 4 are net **negative expectancy** with this specific trade rule,
  consistently across all 3 regimes tested (2010-15 / 2016-20 /
  2021-26) — 12 of 12 slices negative. This is not a platform failure;
  a naive first-pass rule not showing raw edge is a normal backtest
  outcome and exactly why scoring/filtering exists before risking
  capital.
- Cash anchor loses less than macro in both setups (breakout: -0.086R
  vs -0.247R; fade: -0.075R vs -0.220R) — consistent with the Phase 2
  finding that cash-anchor behavior is more genuinely directional.
- Expectancy trends less-negative in more recent years across all 4.
  **Flagged caveat, not a confirmed finding**: slippage/commission are
  fixed in dollar terms while NQ's price level rose ~10x over the
  period, so the same $5 round-turn cost is a shrinking fraction of a
  (points-scaling) stop distance in later years — some or all of the
  "improvement" may be this cost-scaling artifact, not real alpha
  decay recovering. Would need proportional (e.g. ATR-based) costs/
  stops to separate the two.
- Output: `data/processed/backtest_orb_breakout.parquet`,
  `data/processed/backtest_orb_fade.parquet`
- `tests/test_backtest.py` (6 tests, all passing). 31 pytest tests
  passing project-wide.

## Current State — Stop/Target Sweep COMPLETE (no raw edge found)
User chose "try alternative stop/target rules" over the other two
options. `sweep_targets()` in `engine.py`: one bar-scan per entry
evaluating multiple target_r values at once (the stop level doesn't
change with target choice, so this avoids re-scanning the full 16-year
history once per target in the sweep -- ~87s total instead of ~4x that).
Cross-validated against `simulate_trades()` for exact agreement
(`test_sweep_matches_single_target_simulation`) before trusting it.

Swept: target_r in {1.0, 1.5, 2.0, 3.0} x 3 stop variants (orb_breakout's
opposite-OR-level stop, orb_fade's original initial-breakout-price stop,
and a new orb_fade_tight variant -- stop = OR width measured from the
fade entry itself, much narrower than the original) x 2 anchors = 24
combinations. `data/processed/backtest_sweep.parquet`,
`scripts/run_sweep_report.py`.

**Result: none of the 24 combinations show positive expectancy, and
none are positive in all 3 regimes** (23 of 24 are negative in every
single regime tested; the one exception is negative overall, just
barely positive in the most recent regime alone). This was cross-checked
for correctness, not just accepted at face value — the sweep engine
exactly reproduces the original single-target simulator's numbers, so
this isn't a code bug.

This is the correct, disciplined conclusion, not a dead end: raw ORB and
ORB-fade, with simple fixed-R trade management, don't have a
demonstrable edge on NQ over this reasonably wide parameter range. A
real edge, if one exists here, more likely comes from filtering to a
higher-quality subset of occurrences (Phase 4 scoring) than from tuning
stop/target further on the same 16-year sample — further tuning risks
overfitting to noise rather than finding something real.

## Current State — Phase 4 (Trade Scoring), first pass COMPLETE
User said "continue with phase 4 or whatever you recommend... do
anything else you think would be good before starting." Before building
the scoring system, ran an exploratory factor pass on the existing
backtest trades (Tier, day-of-week, OR-width quartile, each x anchor x
setup) to find out what should actually be scored, rather than guessing.

**Exploratory findings** (data/processed/_explore_* -- scratch, since
superseded by scoring_trades.parquet):
- No single factor slice (tier, day-of-week, OR-width quartile) shows a
  clean positive/regime-consistent edge on its own — comprehensively
  negative across every cell tested.
- **Real interaction found**: Tier flips sign by setup type. Tier 3 (big
  scheduled events) makes breakout trades worse (more likely pure noise/
  overreaction) but makes fade trades better (more likely something
  real to reverse against) — cash-anchor fade on Tier 3 was the single
  best cell tested (-0.04R); cash-anchor breakout on Tier 3 was the
  worst (-0.11R).
- OR width has a consistent direction across both setup types: wider =
  less bad.
- A stacked combination (cash + Friday + tier<=1, breakout) got close to
  breakeven (-0.002R) — flagged explicitly as likely multiple-comparisons
  luck from searching many slices, not presented as a real finding.

This pointed toward a multi-factor **score** (combining several weak
signals) rather than hunting for one filter, which is what Phase 4
originally called for anyway.

`src/nqlab/scoring/`:
- `features.py`: `enrich_trades()` joins Tier, OR-width percentile
  (within anchor), and day-of-week onto any trades table
- `score.py`: `compute_score()` — anchor, tier (direction flips by
  setup type per the finding above), OR-width, day-of-week, each
  contributing roughly [-1,+1] before a hand-adjustable weight
  (`ScoreWeights`). Not fit by an optimizer on this data — that would be
  a worse overfitting problem than the exploration already flagged.
- `validate.py`: `quintile_report()` (does expectancy track the score?)
  and `fit_directions()` + `out_of_sample_report()` — refits the three
  directional lookups (which anchor/tier/day is "good") using **only**
  a training window, so the score can be validated on a completely
  unseen later window instead of the same history the directions were
  read off of.

**Result, `scripts/run_scoring.py`:**
- In-sample (directions read off the full 2010-2026 history — a sanity
  check that the mechanism works, not a real test): win rate and
  expectancy increase cleanly Q1->Q5, Spearman 0.99.
- **Out-of-sample (directions fit on 2010-2020 only, tested purely on
  2021-2026 — the real test)**: win rate 31%->41%, expectancy -0.154R
  ->-0.024R from Q1 to Q4 (Q5 dips slightly to -0.039R), Spearman 0.91.
  The same rule learned on one period continues to meaningfully rank
  trades by quality on a period it never saw. No quintile is net
  positive yet, but the score has real, validated out-of-sample
  discriminative power — a legitimate result even without a profitable
  bucket.
- `tests/test_scoring.py` (6 tests, all passing, including a guard on
  the out-of-sample correlation not regressing). 39 pytest tests
  passing project-wide.

## Resolved — the Phase 3 cost-scaling caveat was checked, not a bug
Earlier flagged: expectancy trending less-negative in later regimes
might be a cost-model artifact (fixed $ slippage/commission against
NQ's ~10x price rise). Checked directly: fixed round-turn cost (1 tick
slippage + $2.50/side commission = 0.75pts) as a fraction of typical
trade risk actually did shrink — 7.3% (2010-15) -> 2.9% (2016-20) ->
1.0% (2021-26). But this is **not an artifact to fix**: NQ's tick size
and typical commission genuinely are fixed in dollar terms in real
trading regardless of index level, and OR width (so dollar risk/trade)
grew right along with the index's ~5.7x rise. The trend is real and
accurately modeled, not a measurement error. Worth having actually
tested this instead of leaving it as an open question.

## Session summary artifact
Published a consolidated Phase 1-4 dashboard (data quality, both
setups' behavior, the sweep result, the out-of-sample quintile chart) —
useful as a single place to review everything built in one session
rather than piecing it together from CLAUDE.md history.

Two legitimate paths were open at that point (push scoring further, or
reconsider the base setups) — the user chose neither yet and instead
asked to move to Phase 5. Recorded here since it's still true and
unresolved: nothing is net positive even in the top scored quintile.
Phase 5 below is explicitly scoped around that fact.

## Current State — Phase 5 (Automation) kickoff, safety layer COMPLETE
User asked to move straight to automation. Important thing flagged
before starting: **there is no validated profitable strategy yet** —
every backtested combination lost money, and even the best-scored
quintile is still negative expectancy, just closer to breakeven.
Automating a strategy with no demonstrated edge would mean
systematically losing real money, just somewhat more slowly.

Resolution, agreed with the user: Phase 5 starts as **paper trading
only** (zero real capital), explicitly framed as continued out-of-
sample validation — does the score's ranking still hold up in live,
forward-looking conditions the same way it held up on the 2021-2026
holdout — not as "the strategy is proven, go live." Live trading is
out of scope until something actually shows a real edge.

**Broker: pivoted from Tradovate to Interactive Brokers.** Tradovate's
signup is restricted (Ontario residents only, per the user, discovered
when they tried to sign up) so it's not usable here. IBKR was the other
broker named in the original plan and doesn't have that restriction.
Tradeoff worth being upfront about: unlike Tradovate's plain REST API,
IBKR requires **IB Gateway** (the lighter headless option, not full
TWS) running and logged in as a background process for the API to
connect to at all — real operational overhead for something meant to
run unattended (reconnect handling, staying logged in). Not a blocker,
just a genuine cost of this broker choice that the execution loop will
need to handle explicitly rather than assume away.

User is starting from scratch with IBKR (new account, needs approval —
realistically a multi-day external process, nothing to do on our side
until it clears). While that's pending, built the part that doesn't
need broker credentials: the safety layer, deliberately before any
order-placement code exists.

`src/nqlab/broker/safety.py`:
- Broker-agnostic by design — knows nothing about IBKR specifically,
  just answers "is this order allowed" given a reported state (position,
  today's realized P&L, trade count). Keeps it testable without a live
  connection and reusable if the broker choice changes again.
- **Kill switch is file-based** (`logs/KILL_SWITCH`), not an in-memory
  flag — engaging it (even manually, outside Python) blocks all new
  orders immediately and survives a process restart or crash. A safety
  mechanism defeated by restarting the process it constrains isn't one.
- Position-limit check uses **signed** order quantities so a reducing
  order (closing/shrinking a position) is never blocked, even exactly
  at the limit — a safety gate should never prevent cutting risk. An
  earlier design used `abs(current)+abs(order)`, which would have
  wrongly blocked closing trades; caught during design review before
  any code was written, then locked in with a dedicated regression test
  (`test_position_limit_never_blocks_a_reducing_order`).
- Daily loss limit checks realized P&L only, not unrealized/mark-to-
  market — keeps the gate independent of needing a live price feed;
  an open position's own stop bounds its unrealized risk instead.

`src/nqlab/broker/audit_log.py`: JSONL, one file per UTC date in
`logs/trading/`, one line per event (order, fill, safety decision) —
per the original plan's "log every order, fill, and system decision."

`tests/test_safety.py` (9 tests, all passing, including the reducing-
order and kill-switch-persistence cases above). 48 pytest tests passing
project-wide.

## Next Step
Blocked on the user's IBKR account approval (external, real-world
timeline). Once that clears:
- IB Gateway setup + a thin `nqlab.broker.ibkr` client (likely via
  `ib_async`) for: account/position query, paper order submission,
  fill events — wired through `SafetyGate` for every order, no
  exceptions
- Decide which scored setups actually get paper-traded (top quintile
  only? all of them, logged with their score, to keep building
  out-of-sample evidence either way?) — worth a real conversation once
  the broker connection exists, not a default to slide into
- A live/near-live data feed for the execution loop (Tradovate would
  have bundled this; IBKR market data entitlements need checking against
  the paper account specifically)

## Communication Style
Short, direct answers. Small code pieces the user tests immediately.
Explain the reasoning behind technical choices in plain language.
Flag assumptions about strategy, data, or risk before assuming them.
Ask one direct question at a time when a decision depends on the
user's trading rules rather than general best practice.
EOF