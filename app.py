import streamlit as st
from mysql.connector import Error

from cricketiq.db import connect_db
from cricketiq.fantasy_scores import score_batter
from cricketiq.player_comparison import render_comparison
from cricketiq.players import recent_batting_performances, search_batters


st.set_page_config(page_title="CricketIQ")
 
page = st.sidebar.radio("Page", ["Player profile", "Fantasy comparison"])
if page == "Fantasy comparison":
    render_comparison()
    st.stop()
st.title("CricketIQ")
st.caption("Historical BBL batting performances")

search_text = st.text_input("Search for a batter", placeholder="Try Nevill").strip()

if not search_text:
    st.info("Enter part of a batter's name to search your imported matches.")
    st.stop()

try:
    with connect_db() as connection:
        batters = search_batters(connection, search_text)

        if not batters:
            st.info("No batters found in your imported matches.")
            st.stop()

        batter = st.selectbox("Chose a batter", batters, index=None)

        if batter is None:
            st.stop()


        performance = recent_batting_performances(connection, batter)

except (Error, KeyError, ValueError):
    st.error("The match database is unavailable. Check that MYSQL is running and review your .env settings")
    st.stop()

st.header(batter)
st.subheader("Recent batting performances")

if not performance:
    st.info("No batting performances by this player.")
    st.stop()

st.metric("Latest match runs", int(performance[0]["batting_runs"]))

st.table([
    {
        "Date": match["match_date"].isoformat(),
        "Match": f"{match['team_one']} vs {match['team_two']}",
        "Batting runs": int(match["batting_runs"]),
    }
    for match in performance
])

st.subheader("Historical fantasy estimate")
st.caption("Independent retrospective calculation using the 2026-27 scoring reference.")
st.caption("Official score publication is disabled. Unknown scoring events are withheld.")

#Selects a real match only when the performance includes a source ID
matches = {
    match["cricsheet_match_id"]: (
        f"{match['match_date'].isoformat()} , "
        f"{match['team_one']} vs {match['team_two']} . {match['cricsheet_match_id']}"
    )
    for match in performance if "cricsheet_match_id" in match
}

if matches:
    source_id = st.selectbox(
        "Match for fantasy calculation", list(matches), format_func=matches.get,
        key="fantasy_match",
    )
    if st.button("Calculate fantasy estimate"):
        try:
            with connect_db() as connection:
                try:
                    score, version, season = score_batter(connection, source_id, batter)
                    connection.commit()
                except Exception:
                    connection.rollback()
                    raise
        except ValueError as exc:
            st.warning(f"Scoring unavailable: {exc}")
        except (Error, KeyError):
            st.error("Fantasy calculation unavailable. Check the migration and database connection.")
        else:
            st.caption(f"Match season: {season} · Rules: {version} · Completeness: {score.completeness}")
            if score.total_points is None:
                st.metric("Known subtotal (partial)", score.known_subtotal)
                st.warning("Some components could not be resolved. Full estimate unavailable.")
            else:
                st.metric("Estimated fantasy points", score.total_points)
            st.table([
                {
                    "Rule": component.rule_code,
                    "Points": component.points if component.points is not None else "Unknown",
                    "Explanation": component.explanation,
                }
                for component in score.components
            ])
