import os
from contextlib import nullcontext
from datetime import date
from pathlib import Path
from unittest.mock import Mock
from uuid import uuid4

import pytest

from cricketiq.fantasy_scores import derive_stats, score_batter
from cricketiq.scoring import MatchStats, calculate_score, load_rules


def delivery(**changes):
    row = {
        "innings_id": 1, "over_number": 0, "batting_team": "Team A",
        "is_super_over": False, "miscounted_overs": {},
        "batter_id": "a", "bowler_id": "b",
        "batter_runs": 0, "total_runs": 0, "extras_detail": {},
        "is_legal_ball": True, "counts_as_ball_faced": True,
    }
    return row | changes


def test_multi_run_wide_deduction_is_unresolved():
    stats = derive_stats(
        [delivery(total_runs=5, extras_detail={"wides": 5}, is_legal_ball=False)],
        [], {}, "b", "Team B", 6, True, "2019/20",
    )
    assert stats.extra_events is None
    assert stats.runs_conceded == 5


def test_ambiguous_run_out_does_not_assign_points():
    wicket = {
        "wicket_id": 1, "bowler_id": "b", "batting_team": "Team A",
        "is_super_over": False, "dismissal_type": "run out",
        "credited_to_bowler": False,
    }
    stats = derive_stats(
        [delivery()], [wicket], {1: ["b", "c"]},
        "b", "Team B", 6, True, "2019/20",
    )
    assert stats.run_outs is None
    assert stats.wickets == 0


def test_super_over_keeps_total_partial():
    stats = derive_stats(
        [delivery(is_super_over=True, batter_runs=6, total_runs=6)],
        [], {}, "a", "Team A", 6, True, "2019/20",
    )
    score = calculate_score(stats, load_rules())
    assert score.completeness == "partial"
    assert score.total_points is None
    assert score.known_subtotal == 0


def test_profile_displays_partial_estimate(monkeypatch):
    from streamlit.testing.v1 import AppTest
    from cricketiq import db, fantasy_scores, players

    connection = Mock()
    monkeypatch.setattr(db, "connect_db", lambda: nullcontext(connection))
    monkeypatch.setattr(players, "search_batters", lambda conn, text: ["PM Nevill"])
    monkeypatch.setattr(players, "recent_batting_performances", lambda conn, name: [{
        "cricsheet_match_id": "524920", "match_date": date(2011, 12, 21),
        "team_one": "Hobart Hurricanes", "team_two": "Sydney Sixers", "batting_runs": 3,
    }])
    score = calculate_score(MatchStats(runs=3, run_outs=None), load_rules())
    get_score = Mock(return_value=(score, "0.2-primary-reviewed", "2011/12"))
    monkeypatch.setattr(fantasy_scores, "score_batter", get_score)

    app_file = Path(__file__).resolve().parents[1] / "app.py"
    page = AppTest.from_file(str(app_file), default_timeout=15).run()
    page.text_input[0].set_value("nevill").run()
    page.selectbox[0].set_value("PM Nevill").run()
    page.button[0].click().run()

    assert not page.exception
    get_score.assert_called_once_with(connection, "524920", "PM Nevill")
    connection.commit.assert_called_once()
    assert page.metric[1].label == "Known subtotal (partial)"
    assert page.metric[1].value == "3"
    assert "unavailable" in page.warning[0].value


@pytest.mark.skipif(
    os.environ.get("CRICKETIQ_TEST_MYSQL") != "1",
    reason="Set CRICKETIQ_TEST_MYSQL=1 to run database tests.",
)
def test_persist_score_and_duplicate_calculation(tmp_path):
    from cricketiq.db import connect_db
    from cricketiq.import_matches import enrich_match
    import json

    suffix = uuid4().hex[:8]
    path = tmp_path / f"score-test-{suffix}.json"
    batter = f"Batter {suffix}"
    other = f"Other {suffix}"
    bowler = f"Bowler {suffix}"
    path.write_text(json.dumps({
        "meta": {"revision": 1, "data_version": "1.3.0"},
        "info": {
            "dates": ["2020-01-01"], "teams": ["Team A", "Team B"],
            "season": "2019/20", "balls_per_over": 6,
            "players": {"Team A": [batter, other], "Team B": [bowler]},
            "registry": {"people": {batter: f"a-{suffix}", other: f"b-{suffix}", bowler: f"c-{suffix}"}},
        },
        "innings": [{"team": "Team A", "overs": [{"over": 0, "deliveries": [{
            "actual_delivery": "0.1", "batter": batter, "non_striker": other,
            "bowler": bowler, "runs": {"batter": 3, "extras": 0, "total": 3},
        }]}]}],
    }), encoding="utf-8")

    with connect_db(database="cricketiq_test") as connection:
        try:
            assert enrich_match(connection, path) == "imported"
            first, version, season = score_batter(connection, path.stem, batter)
            repeat, _, _ = score_batter(connection, path.stem, batter)
            assert first == repeat
            assert first.total_points == 3
            assert version == "0.2-primary-reviewed"
            assert season == "2019/20"
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT COUNT(*)
                    FROM fantasy_scores s JOIN matches m ON m.match_id = s.match_id
                    WHERE m.cricsheet_match_id = %s
                    """,
                    (path.stem,),
                )
                assert cursor.fetchone()[0] == 1
        finally:
            connection.rollback()
