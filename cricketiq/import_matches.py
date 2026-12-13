import argparse
import hashlib
import json
from pathlib import Path

from cricketiq.db import connect_db


BOWLER_WICKETS = {
    "bowled", "caught", "caught and bowled", "lbw", "stumped", "hit wicket",
}
OTHER_DISMISSALS = {
    "run out", "retired hurt", "retired out", "timed out",
    "obstructing the field", "handled the ball", "hit the ball twice",
}


def player_id(registry, name):
    identifier = registry.get(name)
    if not isinstance(identifier, str) or not identifier.strip():
        raise ValueError(f"Missing Cricsheet identity for {name!r}; review required.")
    return identifier


def register_player(cursor, match_id, registry, name, team, listed):
    identifier = player_id(registry, name)
    cursor.execute(
        """
        INSERT INTO players (player_id, display_name)
        VALUES (%s, %s)
        ON DUPLICATE KEY UPDATE display_name = players.display_name
        """,
        (identifier, name),
    )
    cursor.execute(
        "SELECT team_name FROM match_players WHERE match_id = %s AND player_id = %s",
        (match_id, identifier),
    )
    previous = cursor.fetchone()
    if previous:
        if previous["team_name"] != team:
            raise ValueError(f"Conflicting team for {name!r}; review required.")
    else:
        cursor.execute(
            """
            INSERT INTO match_players (match_id, player_id, team_name, listed_in_lineup)
            VALUES (%s, %s, %s, %s)
            """,
            (match_id, identifier, team, listed),
        )
    return identifier


def delivery_flags(delivery):
    runs = delivery["runs"]
    extras = delivery.get("extras")
    if extras is None:
        if runs["extras"] == 0:
            extras = {}
        else:
            return None, None, None

    wide = extras.get("wides", 0) > 0
    no_ball = extras.get("noballs", 0) > 0
    if wide and no_ball:
        raise ValueError("Delivery is flagged as both a wide and a no-ball.")

    non_striker = delivery["non_striker"]
    uncertain_delivery = any(
        wicket["player_out"] == non_striker and wicket["kind"] == "run out"
        for wicket in delivery.get("wickets", [])
    )
    if wide:
        legal_ball, ball_faced = False, False
    elif no_ball:
        legal_ball, ball_faced = False, None
    elif uncertain_delivery:
        legal_ball, ball_faced = None, None
    else:
        legal_ball, ball_faced = True, True

    return extras, legal_ball, ball_faced


def json_value(value):
    return None if value is None else json.dumps(value)


def record_wickets(cursor, match_id, delivery_id, delivery, registry,
                   batting_team, bowling_team):
    for number, wicket in enumerate(delivery.get("wickets", []), start=1):
        dismissed = register_player(
            cursor, match_id, registry, wicket["player_out"], batting_team, False
        )
        kind = wicket["kind"]
        fielders = wicket.get("fielders", [])
        if kind == "caught and bowled" and not fielders:
            fielders = [{"name": delivery["bowler"]}]

        bowler_credit = None
        if kind in BOWLER_WICKETS:
            bowler_credit = True
        elif kind in OTHER_DISMISSALS:
            bowler_credit = False

        cursor.execute(
            """
            INSERT INTO wickets (
                delivery_id, wicket_number, dismissed_player_id,
                dismissal_type, credited_to_bowler, fielders_known
            ) VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (delivery_id, number, dismissed, kind, bowler_credit, bool(fielders)),
        )
        wicket_id = cursor.lastrowid
        for fielding_number, fielder in enumerate(fielders, start=1):
            identifier = register_player(
                cursor, match_id, registry, fielder["name"], bowling_team, False
            )
            cursor.execute(
                """
                INSERT INTO wicket_fielders (wicket_id, fielder_id, fielder_number)
                VALUES (%s, %s, %s)
                """,
                (wicket_id, identifier, fielding_number),
            )


def enrich_match(connection, match_path: Path) -> str:
    """Insert a new match or enrich a matching v0.1 record.

    The caller owns the transaction. Changed source revisions require review.
    """
    raw = match_path.read_bytes()
    match = json.loads(raw)
    checksum = hashlib.sha256(raw).hexdigest()
    source_id = match_path.stem
    info = match["info"]
    meta = match["meta"]
    revision = meta["revision"]
    registry = info["registry"]["people"]
    teams = info["teams"]
    if len(teams) != 2:
        raise ValueError("Expected exactly two teams.")
    team_one, team_two = teams

    with connection.cursor(dictionary=True) as cursor:
        cursor.execute(
            """
            SELECT match_id, match_date, team_one, team_two, current_source_revision
            FROM matches WHERE cricsheet_match_id = %s FOR UPDATE
            """,
            (source_id,),
        )
        existing = cursor.fetchone()
        if existing and existing["current_source_revision"] is not None:
            cursor.execute(
                """
                SELECT file_checksum FROM match_sources
                WHERE match_id = %s AND source_revision = %s
                """,
                (existing["match_id"], existing["current_source_revision"]),
            )
            source = cursor.fetchone()
            if existing["current_source_revision"] == revision and source["file_checksum"] == checksum:
                return "already enriched"
            raise ValueError(f"Match {source_id} has changed; review the source revision before replacing data.")

        if existing:
            if (existing["match_date"].isoformat(), existing["team_one"], existing["team_two"]) != (
                info["dates"][0], team_one, team_two
            ):
                raise ValueError("Existing match metadata differs from source.")
            match_id = existing["match_id"]
        else:
            cursor.execute(
                """
                INSERT INTO matches (cricsheet_match_id, match_date, team_one, team_two)
                VALUES (%s, %s, %s, %s)
                """,
                (source_id, info["dates"][0], team_one, team_two),
            )
            match_id = cursor.lastrowid

        cursor.execute(
            """
            INSERT INTO match_sources (
                match_id, source_revision, source_name, source_filename,
                file_checksum, format_version
            ) VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (match_id, revision, "Cricsheet", match_path.name, checksum, meta["data_version"]),
        )

        for team, names in info["players"].items():
            if team not in teams:
                raise ValueError(f"Unknown team: {team!r}")
            for name in names:
                register_player(cursor, match_id, registry, name, team, True)

        cursor.execute(
            """
            SELECT innings_id, innings_number, batting_team
            FROM innings WHERE match_id = %s ORDER BY innings_number
            """,
            (match_id,),
        )
        existing_innings = cursor.fetchall()
        if existing and len(existing_innings) != len(match["innings"]):
            raise ValueError("Existing innings count differs from source.")

        for innings_number, innings in enumerate(match["innings"], start=1):
            team = innings["team"]
            if team not in teams:
                raise ValueError(f"Unknown batting team: {team!r}")
            bowling_team = team_two if team == team_one else team_one

            if existing:
                stored = existing_innings[innings_number - 1]
                if stored["innings_number"] != innings_number or stored["batting_team"] != team:
                    raise ValueError("Existing innings differs from source.")
                innings_id = stored["innings_id"]
            else:
                cursor.execute(
                    """
                    INSERT INTO innings (match_id, innings_number, batting_team)
                    VALUES (%s, %s, %s)
                    """,
                    (match_id, innings_number, team),
                )
                innings_id = cursor.lastrowid

            cursor.execute(
                """
                UPDATE innings SET is_super_over = %s, miscounted_overs = %s
                WHERE innings_id = %s
                """,
                (innings.get("super_over", False), json_value(innings.get("miscounted_overs", {})), innings_id),
            )
            cursor.execute(
                """
                SELECT delivery_id, delivery_number, over_number, batter_name,
                       bowler_name, batter_runs, extras_runs, total_runs
                FROM deliveries WHERE innings_id = %s ORDER BY delivery_number
                """,
                (innings_id,),
            )
            stored_deliveries = cursor.fetchall()
            source_deliveries = [
                (over["over"], delivery)
                for over in innings["overs"] for delivery in over["deliveries"]
            ]
            if existing and len(stored_deliveries) != len(source_deliveries):
                raise ValueError("Existing delivery count differs from source.")

            for number, (over_number, delivery) in enumerate(source_deliveries, start=1):
                runs = delivery["runs"]
                base = (
                    number, over_number, delivery["batter"], delivery["bowler"],
                    runs["batter"], runs["extras"], runs["total"],
                )
                if existing:
                    row = stored_deliveries[number - 1]
                    fields = (
                        "delivery_number", "over_number", "batter_name", "bowler_name",
                        "batter_runs", "extras_runs", "total_runs",
                    )
                    if tuple(row[field] for field in fields) != base:
                        raise ValueError(f"Delivery {number} differs from the existing source.")
                    delivery_id = row["delivery_id"]
                else:
                    cursor.execute(
                        """
                        INSERT INTO deliveries (
                            innings_id, delivery_number, over_number, batter_name,
                            bowler_name, batter_runs, extras_runs, total_runs
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                        (innings_id, *base),
                    )
                    delivery_id = cursor.lastrowid

                batter = register_player(cursor, match_id, registry, delivery["batter"], team, False)
                bowler = register_player(cursor, match_id, registry, delivery["bowler"], bowling_team, False)
                non_striker = register_player(cursor, match_id, registry, delivery["non_striker"], team, False)
                extras, legal_ball, ball_faced = delivery_flags(delivery)
                cursor.execute(
                    """
                    UPDATE deliveries SET batter_id = %s, bowler_id = %s,
                        non_striker_id = %s, actual_delivery = %s,
                        is_legal_ball = %s, counts_as_ball_faced = %s,
                        is_non_boundary = %s, extras_detail = %s,
                        replacement_details = %s
                    WHERE delivery_id = %s
                    """,
                    (
                        batter, bowler, non_striker, delivery.get("actual_delivery"),
                        legal_ball, ball_faced, runs.get("non_boundary", False),
                        json_value(extras), json_value(delivery.get("replacements", {})),
                        delivery_id,
                    ),
                )
                record_wickets(
                    cursor, match_id, delivery_id, delivery, registry, team, bowling_team
                )

        cursor.execute(
            """
            UPDATE matches SET season = %s, balls_per_over = %s, current_source_revision = %s
            WHERE match_id = %s
            """,
            (info["season"], info["balls_per_over"], revision, match_id),
        )
    return "enriched" if existing else "imported"


def import_match(match_path: Path) -> None:
    with connect_db() as connection:
        try:
            result = enrich_match(connection, match_path)
            connection.commit()
        except Exception:
            connection.rollback()
            raise
    print(f"Match {match_path.stem}: {result}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Import one Cricsheet JSON match.")
    parser.add_argument("match_path", type=Path)
    args = parser.parse_args()
    import_match(args.match_path)
