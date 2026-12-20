"""Regression tests for the Phase 5 safety gate
(src/nqlab/broker/safety.py). This is the module every future order
submission must pass through, so it's tested before any broker
integration exists at all.

Run with: uv run --native-tls pytest tests/test_safety.py -v
"""

from __future__ import annotations

import pytest

from nqlab.broker.safety import (
    SafetyGate,
    TradingLimits,
    TradingState,
    engage_kill_switch,
    kill_switch_engaged,
    release_kill_switch,
)


@pytest.fixture(autouse=True)
def _clean_kill_switch():
    release_kill_switch()
    yield
    release_kill_switch()


def test_order_allowed_within_all_limits() -> None:
    gate = SafetyGate(TradingLimits(max_position_contracts=2, daily_loss_limit_usd=500, max_trades_per_day=10))
    state = TradingState(current_position_contracts=0, daily_realized_pnl_usd=0, trades_today=0)
    decision = gate.check(state, order_contracts=1)
    assert decision.allowed


def test_kill_switch_blocks_everything() -> None:
    gate = SafetyGate(TradingLimits())
    state = TradingState()
    engage_kill_switch("test")
    assert kill_switch_engaged()
    decision = gate.check(state, order_contracts=1)
    assert not decision.allowed
    assert "kill switch" in decision.reason


def test_daily_loss_limit_blocks_new_orders() -> None:
    gate = SafetyGate(TradingLimits(daily_loss_limit_usd=500))
    state = TradingState(daily_realized_pnl_usd=-500)
    decision = gate.check(state, order_contracts=1)
    assert not decision.allowed
    assert "loss limit" in decision.reason


def test_daily_loss_limit_boundary_not_yet_hit() -> None:
    gate = SafetyGate(TradingLimits(daily_loss_limit_usd=500))
    state = TradingState(daily_realized_pnl_usd=-499)
    decision = gate.check(state, order_contracts=1)
    assert decision.allowed


def test_max_trades_per_day_blocks_further_orders() -> None:
    gate = SafetyGate(TradingLimits(max_trades_per_day=5))
    state = TradingState(trades_today=5)
    decision = gate.check(state, order_contracts=1)
    assert not decision.allowed
    assert "max trades" in decision.reason


def test_position_limit_blocks_order_that_increases_exposure() -> None:
    gate = SafetyGate(TradingLimits(max_position_contracts=1))
    state = TradingState(current_position_contracts=1)
    decision = gate.check(state, order_contracts=1)  # would go to 2
    assert not decision.allowed
    assert "exceeding max position" in decision.reason


def test_position_limit_never_blocks_a_reducing_order() -> None:
    """A safety gate must never prevent reducing risk, even exactly at
    the limit -- this is the case that matters most."""
    gate = SafetyGate(TradingLimits(max_position_contracts=1))
    state = TradingState(current_position_contracts=1)
    decision = gate.check(state, order_contracts=-1)  # closes to 0
    assert decision.allowed


def test_position_limit_allows_flipping_within_limit() -> None:
    gate = SafetyGate(TradingLimits(max_position_contracts=1))
    state = TradingState(current_position_contracts=1)
    decision = gate.check(state, order_contracts=-2)  # long 1 -> short 1
    assert decision.allowed


def test_kill_switch_survives_new_gate_instance() -> None:
    """File-based, not in-memory -- a fresh SafetyGate/process must still
    see it engaged."""
    engage_kill_switch("persistence check")
    fresh_gate = SafetyGate(TradingLimits())
    decision = fresh_gate.check(TradingState(), order_contracts=1)
    assert not decision.allowed
