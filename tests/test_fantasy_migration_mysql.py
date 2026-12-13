import json
import os
from pathlib import Path
from uuid import uuid4

import pytest

from cricketiq.db import connect_db
from cricketiq.import_matches import delivery_flags, enrich_match


def test_delivery_flags_distinguish_wides_and_no_balls():
    delivery = {
        "non_striker": "B",
        "runs": {"batter": 0, "extras": 1, "total": 1},
        "extras": {"wides": 1},
    }
    assert delivery_flags(delivery) == ({"wides": 1}, False, False)
    delivery["extras"] = {"noballs": 1}
    assert delivery_flags(delivery) == ({"noballs": 1}, False, None)
    del delivery["extras"]
    assert delivery_flags(delivery) == (None, None, None)


def sample_match(tmp_path: Path) -> Path:
    suffix = uuid4().hex[:8]
    path = tmp_path / f"fantasy-test-{suffix}.json"
    match = {
        "meta": {"revision": 1, "data_version": "1.3.0"},
        "info": {
            "dates": ["2020-01-01"],
            "teams": ["Team A", "Team B"],
            "season": "2019/20",
            "balls_per_over": 6,
            "players": {"Team A": ["A", "B"], "Team B": ["C", "D"]},
            "registry": {"people": {
                "A": f"a-{suffix}", "B": f"b-{suffix}",
                "C": f"c-{suffix}", "D": f"d-{suffix}",
            }},
        },
        "innings": [{
            "team": "Team A",
            "overs": [{
                "over": 0,
                "deliveries": [
                    {
                        "actual_delivery": "0.1",
                        "batter": "A", "bowler": "C", "non_striker": "B",
                        "runs": {"batter": 0, "extras": 1, "total": 1},
                        "extras": {"wides": 1},
                    },
                    {
                        "actual_delivery": "0.2",
                        "batter": "A", "bowler": "C", "non_striker": "B",
                        "runs": {"batter": 0, "extras": 0, "total": 0},
                        "wickets": [{
                            "kind": "caught", "player_out": "A",
                            "fielders": [{"name": "D"}],
                        }],
                    },
                ],
            }],
        }],
    }
    path.write_text(json.dumps(match), encoding="utf-8")
    return path


@pytest.mark.skipif(
    os.environ.get("CRICKETIQ_TEST_MYSQL") != "1",
    reason="Set CRICKETIQ_TEST_MYSQL=1 to run database tests.",
)
@pytest.mark.parametrize("legacy", [False, True])
def test_fantasy_import_and_enrichment(tmp_path, legacy):
    path = sample_match(tmp_path)
    with connect_db(database="cricketiq_test") as connection:
        try:
            if legacy:
                with connection.cursor() as cursor:
                    cursor.execute(
                        """
                        INSERT INTO matches (cricsheet_match_id, match_date, team_one, team_two)
                        VALUES (%s, '2020-01-01', 'Team A', 'Team B')
                        """,
                        (path.stem,),
                    )
                    match_id = cursor.lastrowid
                    cursor.execute(
                        """
                        INSERT INTO innings (match_id, innings_number, batting_team)
                        VALUES (%s, 1, 'Team A')
                        """,
                        (match_id,),
                    )
                    innings_id = cursor.lastrowid
                    cursor.executemany(
                        """
                        INSERT INTO deliveries (
                            innings_id, delivery_number, over_number, batter_name,
                            bowler_name, batter_runs, extras_runs, total_runs
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                        [
                            (innings_id, 1, 0, "A", "C", 0, 1, 1),
                            (innings_id, 2, 0, "A", "C", 0, 0, 0),
                        ],
                    )

            expected = "enriched" if legacy else "imported"
            assert enrich_match(connection, path) == expected
            assert enrich_match(connection, path) == "already enriched"

            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT match_id, current_source_revision
                    FROM matches WHERE cricsheet_match_id = %s
                    """,
                    (path.stem,),
                )
                imported_match_id, revision = cursor.fetchone()
                assert revision == 1
                if legacy:
                    assert imported_match_id == match_id

                cursor.execute(
                    """
                    SELECT d.batter_id, d.is_legal_ball, d.extras_detail
                    FROM deliveries d JOIN innings i ON i.innings_id = d.innings_id
                    WHERE i.match_id = %s ORDER BY d.delivery_number
                    """,
                    (imported_match_id,),
                )
                deliveries = cursor.fetchall()
                assert len(deliveries) == 2
                assert deliveries[0][0] == deliveries[1][0]
                assert deliveries[0][1] == 0 and deliveries[1][1] == 1
                assert json.loads(deliveries[0][2]) == {"wides": 1}

                cursor.execute(
                    """
                    SELECT COUNT(*)
                    FROM wickets w
                    JOIN deliveries d ON d.delivery_id = w.delivery_id
                    JOIN innings i ON i.innings_id = d.innings_id
                    JOIN wicket_fielders f ON f.wicket_id = w.wicket_id
                    WHERE i.match_id = %s AND w.dismissal_type = 'caught'
                    """,
                    (imported_match_id,),
                )
                assert cursor.fetchone()[0] == 1

                cursor.execute(
                    "SELECT COUNT(*) FROM match_sources WHERE match_id = %s",
                    (imported_match_id,),
                )
                assert cursor.fetchone()[0] == 1
        finally:
            connection.rollback()
