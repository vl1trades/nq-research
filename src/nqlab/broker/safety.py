"""Safety layer for Phase 5 automation. Built before any order-placement
code exists -- every future order submission path must go through
SafetyGate.check() first, no exceptions.

Deliberately broker-agnostic: this module knows nothing about IBKR,
Tradovate, or any other broker. It's told the current state (position,
today's realized P&L, trade count) by whatever execution loop eventually
calls it, and only ever answers one question: is this order allowed
right now.

Kill switch is file-based, not an in-memory flag or database row --
creating logs/KILL_SWITCH halts all new orders immediately, from
anywhere (even manually, outside Python entirely, e.g. from a phone via
a synced folder), and survives a process restart or crash. That
robustness is the point: a safety mechanism defeated by the same
process it's meant to constrain, or that resets on restart, isn't one.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

KILL_SWITCH_PATH = Path(__file__).resolve().parents[3] / "logs" / "KILL_SWITCH"


@dataclass
class TradingLimits:
    max_position_contracts: int = 1
    daily_loss_limit_usd: float = 500.0
    max_trades_per_day: int = 20


@dataclass
class TradingState:
    """Current state as reported by the execution loop -- this module
    computes none of it itself, so it can't drift out of sync with
    whatever the real source of truth (the broker) says."""
    current_position_contracts: int = 0  # signed: positive = net long
    daily_realized_pnl_usd: float = 0.0  # realized only -- see module note below
    trades_today: int = 0


@dataclass
class OrderDecision:
    allowed: bool
    reason: str


def kill_switch_engaged() -> bool:
    return KILL_SWITCH_PATH.exists()


def engage_kill_switch(reason: str = "") -> None:
    KILL_SWITCH_PATH.parent.mkdir(parents=True, exist_ok=True)
    KILL_SWITCH_PATH.write_text(reason or "kill switch engaged, no reason given")


def release_kill_switch() -> None:
    KILL_SWITCH_PATH.unlink(missing_ok=True)


class SafetyGate:
    """Daily loss limit checks realized P&L only, not unrealized/mark-to-
    market -- keeps this gate independent of needing a live price feed
    to evaluate. An open position's own stop (from the trade rule) is
    what bounds its unrealized risk, not this gate."""

    def __init__(self, limits: TradingLimits):
        self.limits = limits

    def check(self, state: TradingState, order_contracts: int) -> OrderDecision:
        if kill_switch_engaged():
            return OrderDecision(False, "kill switch engaged")

        if state.daily_realized_pnl_usd <= -abs(self.limits.daily_loss_limit_usd):
            return OrderDecision(False, f"daily loss limit hit (${state.daily_realized_pnl_usd:,.2f})")

        if state.trades_today >= self.limits.max_trades_per_day:
            return OrderDecision(False, f"max trades/day reached ({state.trades_today})")

        # order_contracts is signed (positive = buy, negative = sell), so
        # this is the position size that would RESULT from the order --
        # an order that reduces exposure (moves the position toward zero)
        # always passes, even exactly at the limit.
        prospective_position = state.current_position_contracts + order_contracts
        if abs(prospective_position) > self.limits.max_position_contracts:
            return OrderDecision(
                False,
                f"order would result in {prospective_position} contracts, "
                f"exceeding max position {self.limits.max_position_contracts}",
            )

        return OrderDecision(True, "ok")
