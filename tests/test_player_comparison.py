import os
from contextlib import nullcontext
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest

from cricketiq.db import connect_db
from cricketiq.player_comparison import comparison_rows, filter_and_sort


def player(player_id, name, positions, price, average, matches):
    return {
        "player_id": player_id, "display_name": name, "positions": positions,
        "price_cents": price, "average_points": average, "match_count": matches,
    }


def test_search_and_filter_dual_positions():
    rows = [
        player("a", "A Nevill", "WKP|BAT", 12_500_000, Decimal(25), 2),
        player("b", "B Nevill", "BWL", 15_000_000, Decimal(30), 1),
    ]
    result = filter_and_sort(rows, " NEVILL ", "BAT", "Value (high to low)")
    assert [row["player_id"] for row in result] == ["a"]
    assert result[0]["value"] == Decimal(20)
    assert result[0]["match_count"] == 2


def test_sort_by_price_average_and_value_keeps_unknowns_last():
    rows = [
        player("a", "A", "BAT", 10_000_000, Decimal(20), 1),
        player("b", "B", "BAT", 20_000_000, Decimal(30), 2),
        player("c", "C", "WKP", 5_000_000, None, 0),
        player("d", "D", "BWL", 15_000_000, Decimal(0), 1),
    ]
    for label, expected in [
        ("Price (low to high)", ["c", "a", "d", "b"]),
        ("Average points (high to low)", ["b", "a", "d", "c"]),
        ("Value (high to low)", ["a", "b", "d", "c"]),
    ]:
        ranked = filter_and_sort(rows, "", "All", label)
        assert [row["player_id"] for row in ranked] == expected
        assert next(row for row in ranked if row["player_id"] == "c")["value"] is None
        assert next(row for row in ranked if row["player_id"] == "d")["value"] == 0


def test_comparison_page_shows_snapshot_and_unavailable_metrics(monkeypatch):
    from streamlit.testing.v1 import AppTest
    from cricketiq import player_comparison

    monkeypatch.setattr(player_comparison, "connect_db", lambda: nullcontext(object()))
    monkeypatch.setattr(player_comparison, "list_snapshot_seasons", lambda connection: ["2026-27"])
    monkeypatch.setattr(player_comparison, "latest_snapshot", lambda connection, season: {
        "snapshot_id": 7, "source_name": "Fictional", "effective_at": datetime(2026, 12, 20),
    })
    monkeypatch.setattr(player_comparison, "list_rulesets", lambda connection, season: [
        {"rule_set_id": 8, "version": "test", "status": "draft"},
    ])
    monkeypatch.setattr(player_comparison, "comparison_rows", lambda connection, snapshot, rules: [
        player("a", "A Nevill", "WKP", 12_500_000, Decimal(25), 2),
        player("b", "B Nevill", "BAT", 10_000_000, None, 0),
    ])
    app = Path(__file__).resolve().parents[1] / "app.py"
    page = AppTest.from_file(str(app), default_timeout=15).run()
    page.sidebar.radio[0].set_value("Fantasy comparison").run()
    assert not page.exception
    assert any("2026-12-20 00:00 UTC" in caption.value for caption in page.caption)
    table = page.table[0].value
    assert table["Average fantasy points"].tolist() == ["25.00", "Unavailable"]
    assert table["Matches"].tolist() == [2, 0]
    assert table["Value"].tolist() == ["20.00", "Unavailable"]


@pytest.mark.skipif(os.environ.get("CRICKETIQ_TEST_MYSQL") != "1", reason="MySQL integration test")
def test_averages_use_only_complete_scores_for_the_selected_ruleset_and_revision():
    suffix = uuid4().hex[:10]
    known, unknown = f"known-{suffix}", f"unknown-{suffix}"
    with connect_db(database="cricketiq_test") as connection:
        try:
            with connection.cursor() as cursor:
                cursor.executemany(
                    "INSERT INTO players (player_id, display_name) VALUES (%s, %s)",
                    [(known, "Known"), (unknown, "Unknown")],
                )
                cursor.execute(
                    """
                    INSERT INTO price_snapshots (season, source_name, effective_at, file_checksum)
                    VALUES ('2026-27', 'Fictional', %s, %s)
                    """,
                    (datetime(2026, 12, 20), suffix.ljust(64, "0")),
                )
                snapshot = cursor.lastrowid
                cursor.executemany(
                    "INSERT INTO fantasy_prices (snapshot_id, player_id, price_cents) VALUES (%s, %s, %s)",
                    [(snapshot, known, 12_500_000), (snapshot, unknown, 10_000_000)],
                )
                cursor.executemany(
                    "INSERT INTO position_eligibility (snapshot_id, player_id, position) VALUES (%s, %s, %s)",
                    [(snapshot, known, "BAT"), (snapshot, known, "WKP")],
                )
                selected = make_ruleset(cursor, f"selected-{suffix}")
                other = make_ruleset(cursor, f"other-{suffix}")
                first = make_match(cursor, f"a-{suffix}", known)
                second = make_match(cursor, f"b-{suffix}", known)
                partial = make_match(cursor, f"c-{suffix}", known)
                cursor.executemany(
                    """
                    INSERT INTO fantasy_scores (
                        match_id, source_revision, player_id, rule_set_id, total_points, completeness
                    ) VALUES (%s, %s, %s, %s, %s, %s)
                    """,
                    [
                        (first, 2, known, selected, 10, "complete"),
                        (second, 2, known, selected, 30, "complete"),
                        (partial, 2, known, selected, 100, "partial"),
                        (first, 1, known, selected, 100, "complete"),
                        (first, 2, known, other, 100, "complete"),
                    ],
                )
            rows = {row["player_id"]: row for row in comparison_rows(connection, snapshot, selected)}
            assert rows[known]["average_points"] == 20
            assert rows[known]["match_count"] == 2
            assert set(rows[known]["positions"].split("|")) == {"BAT", "WKP"}
            assert rows[unknown]["average_points"] is None
            assert rows[unknown]["match_count"] == 0
        finally:
            connection.rollback()


def make_ruleset(cursor, version):
    cursor.execute(
        """
        INSERT INTO scoring_rule_sets (season, version, source_url, rules)
        VALUES ('2026-27', %s, 'https://example.org', '{}')
        """,
        (version,),
    )
    return cursor.lastrowid


def make_match(cursor, source_id, player_id):
    cursor.execute(
        """
        INSERT INTO matches (cricsheet_match_id, match_date, team_one, team_two)
        VALUES (%s, '2020-01-01', 'Team A', 'Team B')
        """,
        (source_id,),
    )
    match = cursor.lastrowid
    cursor.execute(
        """
        INSERT INTO match_players (match_id, player_id, team_name, listed_in_lineup)
        VALUES (%s, %s, 'Team A', TRUE)
        """,
        (match, player_id),
    )
    cursor.executemany(
        """
        INSERT INTO match_sources (
            match_id, source_revision, source_name, source_filename, file_checksum, format_version
        ) VALUES (%s, %s, 'Fictional', 'match.json', %s, '1.3.0')
        """,
        [(match, 1, "1" * 64), (match, 2, "2" * 64)],
    )
    cursor.execute("UPDATE matches SET current_source_revision = 2 WHERE match_id = %s", (match,))
    return match


@pytest.mark.parametrize("price_cents", [None, 0])
def test_value_is_unavailable_when_price_is_missing_or_zero(price_cents):
    from cricketiq.player_comparison import format_metric

    rows = [
        player("a", "Example Player", "BAT", price_cents, Decimal(25), 2),
    ]

    result = filter_and_sort(rows, "", "All", "Value (high to low)")

    assert len(result) == 1
    assert result[0]["average_points"] == Decimal(25)
    assert result[0]["match_count"] == 2
    assert result[0]["value"] is None
    assert format_metric(result[0]["value"]) == "Unavailable"
