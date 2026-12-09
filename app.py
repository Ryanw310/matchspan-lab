import streamlit as st
from mysql.connector import Error

from cricketiq.db import connect_db
from cricketiq.players import recent_batting_performances, search_batters


st.set_page_config(page_title="CricketIQ")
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
