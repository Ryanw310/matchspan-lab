import argparse
import json
import os
from pathlib import Path

import mysql.connector
from dotenv import load_dotenv

def import_match(match_path: Path) -> None:
    match = json.loads(match_path.read_text(encoding="utf-8"))
    source_id = match_path.stem
    info = match["info"]
    team_one, team_two = info["teams"]

    project_root = Path(__file__).resolve().parents[1]
    load_dotenv(project_root / ".env")

    connection = mysql.connector.connect(
        host=os.environ.get("DB_HOST", "127.0.0.1"),
        port=int(os.environ.get("DB_PORT", "3306")),
        database=os.environ["DB_NAME"],
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        autocommit=False,
    )

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT match_id FROM matches WHERE cricsheet_match_id = %s",
                (source_id,),
            )
            if cursor.fetchone() is not None:
                print(f"Match {source_id} is already imported")
                return

            cursor.execute(
                """
                INSERT INTO matches
                    (cricsheet_match_id, match_date, team_one, team_two)
                VALUES (%s, %s, %s, %s)
                """,
                (source_id, info["dates"][0], team_one, team_two),
            )
            match_id = cursor.lastrowid

            total_deliveries = 0

            for innings_number, innings in enumerate(match["innings"], start =1):
                cursor.execute(
                    """
                    INSERT INTO innings (match_id, innings_number, batting_team)
                    VALUES(%s, %s, %s)
                    """,
                    (match_id, innings_number, innings["team"]),
                )
                innings_id = cursor.lastrowid

                rows = []
                for over in innings["overs"]:
                    for delivery in over["deliveries"]:
                        runs = delivery["runs"]
                        rows.append(
                            (
                                innings_id,
                                len(rows) + 1,
                                over["over"],
                                delivery["batter"],
                                delivery["bowler"],
                                runs["batter"],
                                runs["extras"],
                                runs["total"],
                            )
                        )

                if rows:
                    cursor.executemany(
                        """
                        INSERT INTO deliveries (
                            innings_id, delivery_number, over_number,
                            batter_name, bowler_name, batter_runs,
                            extras_runs, total_runs
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                        rows,
                    )

                total_deliveries += len(rows)

        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()

    print(f"Imported match {source_id} with {total_deliveries} deliveries.")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Import one Cricsheet JSON match.")
    parser.add_argument("match_path", type = Path)
    args = parser.parse_args()
    import_match(args.match_path)