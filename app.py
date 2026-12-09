from pathlib import Path

import streamlit as st

from cricketiq.cricsheet import batting_runs_by_player

st.set_page_config(page_title="CricketIQ")
st.title("CricketIQ")
st.caption("Hobart Hurricanes vs Sydney Sixers - 21 December 2011")


match_path = Path(__file__).parent / "data" / "sample" / "524920.json"
totals = batting_runs_by_player(match_path)

player = st.selectbox("chose a batter", sorted(totals))
st.metric("Batting runs", totals[player])

