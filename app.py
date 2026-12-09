import streamlit as st

st.set_page_config(page_title="CricketIQ")
st.title("CricketIQ")
st.caption("Historical Big Bash Leauge Statistics")

player_name = st.text_input("Player name")

if player_name.strip():
    st.write(f"Selected player: {player_name.strip()}")