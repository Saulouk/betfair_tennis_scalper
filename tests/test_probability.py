"""Unit tests for the Markov probability model."""

from bot.models import ScoreState
from bot.probability import (
    calculate_player1_win_prob,
    prob_win_game,
    prob_win_match,
    prob_win_set,
)


def _base_state(**kwargs) -> ScoreState:
    defaults = dict(
        match_id="test",
        player1_name="Player A",
        player2_name="Player B",
        server="player1",
        point_score=(0, 0),
        game_score=(0, 0),
        set_score=(0, 0),
        surface="hard",
        player1_serve_pct=0.60,
        player2_serve_pct=0.58,
        player1_serve_is_default=False,
        player2_serve_is_default=False,
        tracked_from_start=True,
        player1_service_games=4,
        player2_service_games=4,
    )
    defaults.update(kwargs)
    return ScoreState(**defaults)


def test_prob_win_game_server_advantage():
    """Server with 65% point win should be favoured from 0-0."""
    p = prob_win_game(0.65, 0, 0)
    assert 0.5 < p < 1.0


def test_prob_win_game_terminal_server_won():
    assert prob_win_game(0.60, 4, 2) == 1.0


def test_prob_win_game_terminal_receiver_won():
    assert prob_win_game(0.60, 2, 4) == 0.0


def test_prob_win_set_even_at_6_all():
    p = prob_win_set(0.60, 0.58, 6, 6)
    assert 0.0 < p < 1.0


def test_prob_win_match_from_start():
    p = prob_win_match(0.60, 0.58, 0, 0, sets_to_win=2)
    assert 0.0 < p < 1.0


def test_calculate_player1_win_prob_returns_valid_odds():
    state = _base_state()
    prob, odds = calculate_player1_win_prob(state)
    assert 0.001 < prob < 0.999
    assert odds > 1.0


def test_favourite_has_lower_odds():
    """Player serving with higher serve % should have lower model odds."""
    fav = _base_state(
        server="player1",
        player1_serve_pct=0.70,
        player2_serve_pct=0.55,
    )
    dog = _base_state(
        server="player2",
        player1_serve_pct=0.55,
        player2_serve_pct=0.70,
    )
    _, odds_fav = calculate_player1_win_prob(fav)
    _, odds_dog = calculate_player1_win_prob(dog)
    assert odds_fav < odds_dog


def test_set_lead_increases_win_prob():
    behind = _base_state(set_score=(0, 1))
    ahead = _base_state(set_score=(1, 0))
    p_behind, _ = calculate_player1_win_prob(behind)
    p_ahead, _ = calculate_player1_win_prob(ahead)
    assert p_ahead > p_behind
