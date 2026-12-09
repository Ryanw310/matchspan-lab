def search_batters(connection, search_text: str) -> list[str]:
    query = """
        SELECT DISTINCT batter_name
        FROM deliveries
        WHERE LOCATE(LOWER(%s), LOWER(batter_name)) > 0
        ORDER BY batter_name
        LIMIT 25
    """

    with connection.cursor() as cursor:
        cursor.execute(query, (search_text,))
        return [name for (name,) in cursor.fetchall()]


def recent_batting_performances(connection, batter_name: str) -> list[dict]:
    query = """
        SELECT
            m.cricsheet_match_id,
            m.match_date,
            m.team_one,
            m.team_two,
            SUM(d.batter_runs) AS batting_runs
        FROM deliveries AS d
        JOIN innings AS i ON i.innings_id = d.innings_id
        JOIN matches AS m ON m.match_id = i.match_id
        WHERE d.batter_name = %s
        GROUP BY
            m.match_id, m.cricsheet_match_id, m.match_date,
            m.team_one, m.team_two
        ORDER BY m.match_date DESC, m.match_id DESC
        LIMIT 5
    """

    with connection.cursor(dictionary=True) as cursor:
        cursor.execute(query, (batter_name,))
        return cursor.fetchall()