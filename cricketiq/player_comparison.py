from decimal import Decimal

from mysql.connector import Error
import streamlit as st

from cricketiq.db import connect_db
from cricketiq.import_prices import latest_snapshot


SORT_OPTIONS = {
    "Price (low to high)": ("price_cents", False),
    "Average points (high to low)": ("average_points", True),
    "Value (high to low)": ("value", True),
}


def list_snapshot_seasons(connection):
    with connection.cursor() as cursor:
        cursor.execute("SELECT DISTINCT season FROM price_snapshots ORDER BY season DESC")
        return [season for (season,) in cursor]


def list_rulesets(connection, season):
    with connection.cursor(dictionary=True) as cursor:
        cursor.execute(
            """
            SELECT rule_set_id, version, status
            FROM scoring_rule_sets
            WHERE season = %s
            ORDER BY reviewed_on DESC, rule_set_id DESC
            """,
            (season,),
        )
        return cursor.fetchall()


def comparison_rows(connection, snapshot_id, rule_set_id):
    with connection.cursor(dictionary=True) as cursor:
        cursor.execute(
            """
            SELECT p.player_id, p.display_name, fp.price_cents, eligibility.positions,
                   history.average_points, COALESCE(history.match_count, 0) AS match_count
            FROM fantasy_prices fp
            JOIN players p ON p.player_id = fp.player_id
            LEFT JOIN (
                SELECT player_id, GROUP_CONCAT(position ORDER BY position SEPARATOR '|') AS positions
                FROM position_eligibility
                WHERE snapshot_id = %s
                GROUP BY player_id
            ) eligibility ON eligibility.player_id = fp.player_id
            LEFT JOIN (
                SELECT s.player_id, AVG(s.total_points) AS average_points, COUNT(*) AS match_count
                FROM fantasy_scores s
                JOIN matches m ON m.match_id = s.match_id
                    AND m.current_source_revision = s.source_revision
                WHERE s.rule_set_id = %s
                    AND s.completeness = 'complete'
                    AND s.total_points IS NOT NULL
                GROUP BY s.player_id
            ) history ON history.player_id = fp.player_id
            WHERE fp.snapshot_id = %s
            """,
            (snapshot_id, rule_set_id, snapshot_id),
        )
        return cursor.fetchall()


def filter_and_sort(rows, search, position, sort_label):
    search = search.strip().casefold()
    result = []
    for row in rows:
        positions = (row["positions"] or "").split("|")
        if search not in row["display_name"].casefold():
            continue
        if position != "All" and position not in positions:
            continue
        average = row["average_points"]
        price = row["price_cents"]
        value = None
        if average is not None and price is not None and price > 0:
            value = Decimal(average) * 10_000_000 / price
        result.append({**row, "value": value})

    key, descending = SORT_OPTIONS[sort_label]
    result.sort(key=lambda row: (row["display_name"].casefold(), row["player_id"]))
    available = [row for row in result if row[key] is not None]
    unavailable = [row for row in result if row[key] is None]
    available.sort(key=lambda row: row[key], reverse=descending)
    return available + unavailable


def load_comparison(connection):
    seasons = list_snapshot_seasons(connection)
    if not seasons:
        st.info("No price snapshots available. Import a price CSV to start.")
        return []

    season = st.selectbox("Snapshot season", seasons)
    snapshot = latest_snapshot(connection, season)
    if snapshot is None:
        st.info("No price snapshot available for this season.")
        return []

    effective = snapshot["effective_at"].strftime("%Y-%m-%d %H:%M UTC")
    st.caption(f"Price snapshot #{snapshot['snapshot_id']} · Effective {effective} · Source: {snapshot['source_name']}")
    rulesets = list_rulesets(connection, season)
    labels = {rule["rule_set_id"]: f"{rule['version']} ({rule['status']})" for rule in rulesets}
    selected = None
    if labels:
        selected = st.selectbox("Scoring ruleset", list(labels), format_func=labels.get)
    else:
        st.info("No saved scoring ruleset for this season. Prices are available, and score metrics are unavailable.")

    return comparison_rows(connection, snapshot["snapshot_id"], selected)


def render_comparison():
    st.title("Fantasy player comparison")
    st.caption("Value is average historical fantasy points per A$100,000 of price.")
    st.caption("Averages use saved complete historical estimates under the selected ruleset and the current match revision.")
    try:
        with connect_db() as connection:
            rows = load_comparison(connection)
    except (Error, KeyError, ValueError):
        st.error("Comparison data is unavailable. Check the MySQL connection and migration.")
        return
    if not rows:
        return

    search = st.text_input("Search players")
    position = st.selectbox("Eligible position", ["All", "BAT", "BWL", "WKP"])
    sort_label = st.selectbox("Sort by", list(SORT_OPTIONS), index=2)
    results = filter_and_sort(rows, search, position, sort_label)
    if not results:
        st.info("No players match the search and position filter.")
        return

    st.table([
        {
            "Player": row["display_name"],
            "Eligible positions": (row["positions"] or "Unavailable").replace("|", ", "),
            "Price": f"A${Decimal(row['price_cents']) / 100:,.2f}" if row["price_cents"] is not None else "Unavailable",
            "Average fantasy points": format_metric(row["average_points"]),
            "Matches": row["match_count"],
            "Value": format_metric(row["value"]),
        }
        for row in results
    ])


def format_metric(value):
    return "Unavailable" if value is None else f"{value:.2f}"
