from contextlib import nullcontext
from datetime import date
from pathlib import Path
from unittest.mock import Mock

from streamlit.testing.v1 import AppTest

from cricketiq import db, players


APP_FILE = Path(__file__).resolve().parents[1] / "app.py"


def test_selecting_a_batter_loads_their_profile(monkeypatch):
    connection = object()
    monkeypatch.setattr(db, "connect_db", lambda: nullcontext(connection))
    monkeypatch.setattr(
        players,
        "search_batters",
        lambda connection, search_text: ["A Nevill", "PM Nevill"],
    )

    get_performances = Mock(return_value=[
        {
            "match_date": date(2011, 12, 21),
            "team_one": "Hobart Hurricanes",
            "team_two": "Sydney Sixers",
            "batting_runs": 3,
        }
    ])
    monkeypatch.setattr(
        players, "recent_batting_performances", get_performances
    )

    page = AppTest.from_file(
        str(APP_FILE),
        default_timeout=15,
        ).run()
    page.text_input[0].set_value("nevill").run()

    assert not page.exception
    assert page.selectbox[0].options == ["A Nevill", "PM Nevill"]
    get_performances.assert_not_called()

    page.selectbox[0].set_value("PM Nevill").run()

    assert not page.exception
    get_performances.assert_called_once_with(connection, "PM Nevill")
    assert page.header[0].value == "PM Nevill"
    assert page.metric[0].label == "Latest match runs"
    assert page.metric[0].value == "3"


def test_search_with_no_matches_shows_empty_state(monkeypatch):
    connection = object()
    monkeypatch.setattr(db, "connect_db", lambda: nullcontext(connection))
    monkeypatch.setattr(players, "search_batters", lambda connection, text: [])

    get_performances = Mock()
    monkeypatch.setattr(
        players, "recent_batting_performances", get_performances
    )

    page = AppTest.from_file(str(APP_FILE)).run()
    page.text_input[0].set_value("zzznomatch").run()

    assert not page.exception
    assert page.info[0].value == "No batters found in your imported matches."
    assert len(page.selectbox) == 0
    get_performances.assert_not_called()