import pytest

from cricketiq.scoring import MatchStats, calculate_score, load_rules


@pytest.fixture
def rules():
    return load_rules()


@pytest.mark.parametrize(
    "runs, balls, expected",
    [(25, 20, 30), (19, 10, 19), (20, 16, 25), (50, 32, 80)],
)
def test_batting_examples(rules, runs, balls, expected):
    score = calculate_score(MatchStats(runs=runs, balls_faced=balls), rules)
    assert score.total_points == expected
    assert score.completeness == "complete"


def test_hundred_milestone_is_unresolved(rules):
    score = calculate_score(MatchStats(runs=100, balls_faced=70), rules)
    assert score.completeness == "partial"
    assert score.total_points is None
    assert score.known_subtotal == 115


@pytest.mark.parametrize(
    "balls, wickets, conceded, dots, maidens, extras, expected",
    [(18, 2, 12, 10, 0, 1, 74), (17, 1, 8, 7, 0, 0, 27),
     (24, 3, 30, 9, 0, 0, 84), (6, 0, 0, 6, 1, 0, 21)],
)
def test_bowling_examples(rules, balls, wickets, conceded, dots, maidens, extras, expected):
    stats = MatchStats(
        legal_balls=balls, wickets=wickets, runs_conceded=conceded,
        dots=dots, maidens=maidens, extra_events=extras,
    )
    assert calculate_score(stats, rules).total_points == expected


def test_fielding_examples(rules):
    score = calculate_score(MatchStats(catches=1, run_outs=1, stumpings=1), rules)
    assert score.total_points == 45


def test_unknown_fielding_is_not_zero(rules):
    score = calculate_score(MatchStats(runs=10, balls_faced=6, run_outs=None), rules)
    assert score.total_points is None
    assert score.known_subtotal == 10
    assert next(c for c in score.components if c.rule_code == "FLD-02").points is None


def test_unknown_balls_faced_blocks_eligible_bonus(rules):
    score = calculate_score(MatchStats(runs=20, balls_faced=None), rules)
    assert score.completeness == "partial"
    assert score.known_subtotal == 20


def test_ineligible_strike_rate_does_not_require_balls(rules):
    assert calculate_score(MatchStats(runs=19, balls_faced=None), rules).total_points == 19
