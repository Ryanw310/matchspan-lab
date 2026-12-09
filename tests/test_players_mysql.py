import os
from pathlib import Path
from uuid import uuid4

import mysql.connector
import pytest
from dotenv import load_dotenv

from cricketiq.players import recent_batting_performances, search_batters


@pytest.mark.skipif(
    os.environ.get("CRICKETIQ_TEST_MYSQL") != "1",
    reason="Set CRICKETIQ_TEST_MYSQL=1 to run the MySQL integration test.",
)
def test_mysql_search_and_batting_total():
    project_directory = Path(__file__).resolve().parents[1]
    load_dotenv(project_directory / ".env")

    suffix = uuid4().hex[:8]
    source_id = f"test-{suffix}"
    batter = f"Test Nevill {suffix}"

    with mysql.connector.connect(
        host=os.environ.get("DB_HOST", "127.0.0.1"),
        port=int(os.environ.get("DB_PORT", "3306")),
        database="cricketiq_test",
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        autocommit=False,
    ) as connection:
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO matches
                        (cricsheet_match_id, match_date, team_one, team_two)
                    VALUES (%s, %s, %s, %s)
                    """,
                    (source_id, "2020-01-01", "Test Team A", "Test Team B"),
                )
                match_id = cursor.lastrowid

                cursor.execute(
                    """
                    INSERT INTO innings (match_id, innings_number, batting_team)
                    VALUES (%s, %s, %s)
                    """,
                    (match_id, 1, "Test Team A"),
                )
                innings_id = cursor.lastrowid

                cursor.executemany(
                    """
                    INSERT INTO deliveries (
                        innings_id, delivery_number, over_number,
                        batter_name, bowler_name, batter_runs,
                        extras_runs, total_runs
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    [
                        (innings_id, 1, 0, batter, "Test Bowler", 1, 0, 1),
                        (innings_id, 2, 0, batter, "Test Bowler", 0, 1, 1),
                        (innings_id, 3, 0, batter, "Test Bowler", 2, 0, 2),
                    ],
                )

            assert search_batters(connection, f"NEVILL {suffix}") == [batter]

            performances = recent_batting_performances(connection, batter)
            assert len(performances) == 1
            assert performances[0]["cricsheet_match_id"] == source_id
            assert performances[0]["batting_runs"] == 3
        finally:
            connection.rollback()