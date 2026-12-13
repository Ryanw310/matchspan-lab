import json
from collections import defaultdict

from cricketiq.scoring import MatchStats, Score, calculate_score, load_rules


def json_object(value):
    return json.loads(value) if isinstance(value, str) else value


def load_match_stats(connection, match_id, player_id, team, balls_per_over, listed, season):
    with connection.cursor(dictionary=True) as cursor:
        cursor.execute(
            """
            SELECT d.*, i.batting_team, i.is_super_over, i.miscounted_overs
            FROM deliveries d JOIN innings i ON i.innings_id = d.innings_id
            WHERE i.match_id = %s
            ORDER BY i.innings_number, d.delivery_number
            """,
            (match_id,),
        )
        deliveries = cursor.fetchall()
        cursor.execute(
            """
            SELECT w.*, d.bowler_id, i.batting_team, i.is_super_over
            FROM wickets w
            JOIN deliveries d ON d.delivery_id = w.delivery_id
            JOIN innings i ON i.innings_id = d.innings_id
            WHERE i.match_id = %s
            """,
            (match_id,),
        )
        wickets = cursor.fetchall()
        cursor.execute(
            """
            SELECT f.wicket_id, f.fielder_id
            FROM wicket_fielders f JOIN wickets w ON w.wicket_id = f.wicket_id
            JOIN deliveries d ON d.delivery_id = w.delivery_id
            JOIN innings i ON i.innings_id = d.innings_id
            WHERE i.match_id = %s
            """,
            (match_id,),
        )
        fielders = defaultdict(list)
        for row in cursor.fetchall():
            fielders[row["wicket_id"]].append(row["fielder_id"])

    return derive_stats(deliveries, wickets, fielders, player_id, team, balls_per_over, listed, season)


def derive_stats(deliveries, wickets, fielders, player_id, team, balls_per_over, listed, season):
    warnings = []
    if not listed or season.replace("/", "-") == "2026-27":
        warnings.append("Fantasy playing eligibility is not established by the source data.")
    if not deliveries or any(
        d["is_super_over"] is None or not d["batter_id"] or not d["bowler_id"]
        for d in deliveries
    ):
        raise ValueError("Reimport or enrich this match before calculatig a score.")
    if any(d["is_super_over"] for d in deliveries):
        warnings.append("Super Over events excluded provisionally; official policy unresolved.")
    normal = [d for d in deliveries if not d["is_super_over"]]
    batting = [d for d in normal if d["batter_id"] == player_id]
    bowling = [d for d in normal if d["bowler_id"] == player_id]
    legal = None if any(d["is_legal_ball"] is None for d in bowling) else sum(
        bool(d["is_legal_ball"]) for d in bowling
    )
    faced = None if any(d["counts_as_ball_faced"] is None for d in batting) else sum(
        bool(d["counts_as_ball_faced"]) for d in batting
    )

    conceded = 0
    dots = 0
    extras_penalty_count = 0
    for d in bowling:
        extras = json_object(d["extras_detail"])
        if extras is None:
            conceded = dots = extras_penalty_count = None
            continue
        wide_no_ball = extras.get("wides", 0) + extras.get("noballs", 0)
        if extras.get("penalty", 0):
            conceded = dots = None
        if conceded is not None:
            conceded += d["batter_runs"] + wide_no_ball
        if dots is not None:
            if d["is_legal_ball"] is None or extras.get("byes", 0) or extras.get("legbyes", 0):
                dots = None
            elif d["is_legal_ball"] and d["total_runs"] == 0:
                dots += 1
        if extras_penalty_count is not None:
            if wide_no_ball > 1:
                extras_penalty_count = None
            else:
                extras_penalty_count += wide_no_ball

    overs = defaultdict(list)
    for d in normal:
        overs[(d["innings_id"], d["over_number"])].append(d)
    maidens = 0
    for deliveries_in_over in overs.values():
        if not any(d["bowler_id"] == player_id for d in deliveries_in_over):
            continue
        over_number = str(deliveries_in_over[0]["over_number"])
        miscounted = json_object(deliveries_in_over[0]["miscounted_overs"])
        if (not balls_per_over or miscounted is None or over_number in miscounted
                or any(d["bowler_id"] != player_id or d["is_legal_ball"] is None
                       or d["extras_detail"] is None for d in deliveries_in_over)):
            maidens = None
            break
        extras_rows = [json_object(d["extras_detail"]) for d in deliveries_in_over]
        if any(e.get("penalty", 0) for e in extras_rows):
            maidens = None
            break
        valid = sum(bool(d["is_legal_ball"]) for d in deliveries_in_over)
        charged = sum(
            d["batter_runs"] + e.get("wides", 0) + e.get("noballs", 0)
            for d, e in zip(deliveries_in_over, extras_rows)
        )
        if valid == balls_per_over and charged == 0:
            maidens += 1

    wicket_count = catches = run_outs = stumpings = 0
    for wicket in wickets:
        if wicket["is_super_over"]:
            continue
        is_bowler = wicket["bowler_id"] == player_id
        kind = wicket["dismissal_type"]
        if is_bowler and wicket_count is not None:
            if wicket["credited_to_bowler"] is None:
                wicket_count = None
            elif wicket["credited_to_bowler"]:
                wicket_count += 1

        if wicket["batting_team"] == team:
            continue
        involved = fielders.get(wicket["wicket_id"], [])
        if kind == "caught and bowled" and is_bowler:
            catches = None  # Combined bowling/fielding credit not established.
        elif kind == "caught" and catches is not None:
            if not involved or (player_id in involved and len(involved) != 1):
                catches = None
            elif player_id in involved:
                catches += 1
        elif kind == "run out" and run_outs is not None:
            if not involved or (player_id in involved and len(involved) > 1):
                run_outs = None
            elif player_id in involved:
                run_outs += 1
        elif kind == "stumped" and stumpings is not None:
            if not involved or (player_id in involved and len(involved) != 1):
                stumpings = None
            elif player_id in involved:
                stumpings += 1

    return MatchStats(
        runs=sum(d["batter_runs"] for d in batting),
        balls_faced=faced,
        wickets=wicket_count,
        legal_balls=legal,
        runs_conceded=conceded,
        balls_per_over=balls_per_over,
        maidens=maidens,
        dots=dots,
        extra_events=extras_penalty_count,
        catches=catches,
        run_outs=run_outs,
        stumpings=stumpings,
        scope_warning=" ".join(warnings) or None,
    )


def register_rules(connection, rules):
    with connection.cursor(dictionary=True) as cursor:
        cursor.execute(
            """
            INSERT INTO scoring_rule_sets (season, version, source_url, rules, status, reviewed_on)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE rule_set_id = scoring_rule_sets.rule_set_id
            """,
            (rules["season"], rules["version"], rules["source_url"], json.dumps(rules),
             rules["status"], rules["reviewed_on"]),
        )
        cursor.execute(
            "SELECT rule_set_id, rules, status FROM scoring_rule_sets WHERE season = %s AND version = %s",
            (rules["season"], rules["version"]),
        )
        saved = cursor.fetchone()
        if json_object(saved["rules"]) != rules or saved["status"] != rules["status"]:
            raise ValueError("Existing ruleset differs. Create a new version before changing it.")
        return saved["rule_set_id"]


def save_score(connection, match_id, revision, player_id, rule_id, score: Score):
    with connection.cursor(dictionary=True) as cursor:
        cursor.execute(
            """
            INSERT INTO fantasy_scores (
                match_id, source_revision, player_id, rule_set_id, total_points, completeness
            ) VALUES (%s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE score_id = LAST_INSERT_ID(score_id)
            """,
            (match_id, revision, player_id, rule_id, score.total_points, score.completeness),
        )
        score_id = cursor.lastrowid
        cursor.execute(
            "SELECT total_points, completeness FROM fantasy_scores WHERE score_id = %s FOR UPDATE",
            (score_id,),
        )
        saved = cursor.fetchone()
        if (saved["total_points"], saved["completeness"]) != (score.total_points, score.completeness):
            raise ValueError("Stored calculation differs; review and version the change.")
        cursor.execute(
            "SELECT rule_code, event_count, points, explanation FROM score_components WHERE score_id = %s",
            (score_id,),
        )
        existing = {
            row["rule_code"]: (row["event_count"], row["points"], row["explanation"])
            for row in cursor.fetchall()
        }
        expected = {
            c.rule_code: (c.event_count, c.points, c.explanation) for c in score.components
        }
        if existing and existing != expected:
            raise ValueError("Stored scoring breakdown differs; review and version the change.")
        if not existing:
            cursor.executemany(
                """
                INSERT INTO score_components (score_id, rule_code, event_count, points, explanation)
                VALUES (%s, %s, %s, %s, %s)
                """,
                [(score_id, c.rule_code, c.event_count, c.points, c.explanation) for c in score.components],
            )
        return score_id


def score_batter(connection, source_id: str, batter_name: str):
    rules = load_rules()
    with connection.cursor(dictionary=True) as cursor:
        cursor.execute(
            """
            SELECT DISTINCT m.match_id, m.season, m.balls_per_over, m.current_source_revision,
                   mp.player_id, mp.team_name, mp.listed_in_lineup
            FROM matches m JOIN innings i ON i.match_id = m.match_id
            JOIN deliveries d ON d.innings_id = i.innings_id
            JOIN match_players mp ON mp.match_id = m.match_id AND mp.player_id = d.batter_id
            WHERE m.cricsheet_match_id = %s AND d.batter_name = %s
            """,
            (source_id, batter_name),
        )
        rows = cursor.fetchall()
    if len(rows) != 1:
        raise ValueError("Player identity missing or ambiguous. Enrich the match and review player IDs.")
    match = rows[0]
    if match["current_source_revision"] is None:
        raise ValueError("Match source revision unavailable.")
    stats = load_match_stats(
        connection, match["match_id"], match["player_id"], match["team_name"],
        match["balls_per_over"], match["listed_in_lineup"], match["season"] or "",
    )
    score = calculate_score(stats, rules)
    rule_id = register_rules(connection, rules)
    save_score(
        connection, match["match_id"], match["current_source_revision"],
        match["player_id"], rule_id, score,
    )
    return score, rules["version"], match["season"]