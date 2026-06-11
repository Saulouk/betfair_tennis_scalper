"""Unit tests for Betfair tick ladder utilities."""

from bot.ticks import (
    LADDER,
    move_ticks,
    nearest_tick,
    spread_in_ticks,
    tick_index,
    tick_increment_at,
    ticks_between,
)


def test_ladder_starts_at_101():
    assert LADDER[0] == 1.01


def test_nearest_tick_rounds_correctly():
    assert nearest_tick(1.995) == 2.0
    assert nearest_tick(2.01) == 2.0
    assert nearest_tick(2.03) == 2.02


def test_ticks_between_increases_with_higher_odds():
    assert ticks_between(1.95, 2.05) > 0
    assert ticks_between(2.05, 1.95) < 0


def test_move_ticks_positive_direction():
    price = 2.00
    higher = move_ticks(price, 3)
    assert higher > price


def test_move_ticks_negative_direction():
    price = 2.00
    lower = move_ticks(price, -3)
    assert lower < price


def test_spread_in_ticks():
    # 1 tick spread at low odds
    assert spread_in_ticks(1.95, 1.96) == 1


def test_tick_increment_at_bands():
    assert tick_increment_at(1.50) == 0.01
    assert tick_increment_at(2.50) == 0.02
    assert tick_increment_at(3.50) == 0.05


def test_tick_index_is_consistent():
    for price in [1.10, 1.95, 2.50, 3.20, 5.00]:
        rounded = nearest_tick(price)
        assert tick_index(rounded) >= 0
