import os
from datetime import datetime
from uuid import uuid4

import pytest

from cricketiq.db import connect_db
from cricketiq.import_prices import import_prices, latest_snapshot, parse_effective_at, parse_prices


def csv_data(*records):
    return ("player_id,price_cents,positions\n" + "\n".join(records) + "\n").encode()


def test_parse_dual_positions():
    rows, errors = parse_prices(csv_data("abc123,12500000,wkp|bat"))
    assert rows == [(2, "abc123", 12_500_000, ["WKP", "BAT"])]
    assert errors == []


def test_reports_invalid_and_duplicate_rows():
    _, errors = parse_prices(csv_data(
        "a,-1,BAT", "b,4.50,BWL", "c,4294967296,WKP",
        "d,100,FLX", "e,100,BAT|BAT", "a,100,BAT",
    ))
    assert [error.split(":")[0] for error in errors] == [
        "Row 2", "Row 3", "Row 4", "Row 5", "Row 6", "Row 7",
    ]


def test_rejects_wrong_header_and_malformed_quoting():
    with pytest.raises(ValueError, match="Row 1"):
        parse_prices(b"player,price,position\na,100,BAT")
    with pytest.raises(ValueError, match="Row 1"):
        parse_prices(b'"unclosed')


def test_effective_date_normalizes_to_utc():
    assert parse_effective_at("2026-12-20T09:00:00+11:00") == datetime(2026, 12, 19, 22)
    with pytest.raises(ValueError, match="timezone"):
        parse_effective_at("2026-12-20T09:00:00")


@pytest.mark.skipif(
    os.environ.get("CRICKETIQ_TEST_MYSQL") != "1",
    reason="Enable the separate MySQL integration database.",
)
def test_snapshot_import_is_idempotent_and_invalid_rows_preserve_previous_snapshot():
    suffix = uuid4().hex[:10]
    player = f"price-test-{suffix}"
    season = "2099-00"
    timestamp = "9998-12-20T09:00:00+11:00"
    raw = csv_data(f"{player},12500000,BAT|WKP")

    with connect_db(database="cricketiq_test") as connection:
        try:
            with connection.cursor() as cursor:
                cursor.execute("INSERT INTO players (player_id, display_name) VALUES (%s, %s)",
                               (player, "Fictional player"))
            snapshot_id, created = import_prices(connection, raw, season, "Fictional", timestamp)
            assert created
            assert import_prices(connection, raw, season, "Fictional", timestamp) == (snapshot_id, False)

            with pytest.raises(ValueError) as exc:
                import_prices(
                    connection, csv_data(f"{player},-1,BAT", f"missing-{suffix},100,BWL"),
                    season, "Fictional", "9998-12-21T09:00:00+11:00",
                )
            assert "Row 2" in str(exc.value)
            assert "Row 3: unmatched player_id" in str(exc.value)
            latest = latest_snapshot(connection, season)
            assert latest["snapshot_id"] == snapshot_id
            assert latest["effective_at"] == datetime(9998, 12, 19, 22)
            assert latest["source_name"] == "Fictional"
            assert latest["player_count"] == 1
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT player_id, price_cents FROM fantasy_prices WHERE snapshot_id = %s",
                    (snapshot_id,),
                )
                assert cursor.fetchall() == [(player, 12_500_000)]
                cursor.execute(
                    "SELECT position FROM position_eligibility WHERE snapshot_id = %s",
                    (snapshot_id,),
                )
                assert {position for (position,) in cursor.fetchall()} == {"BAT", "WKP"}
        finally:
            connection.rollback()
