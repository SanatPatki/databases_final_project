"""Rested | Get started: create a profile (checked against Sleep_Guideline) or continue as an existing one."""
from datetime import date

import mysql.connector
import streamlit as st

import db
import ui

st.set_page_config(page_title="Rested | Get started")
st.title("Get started")

conn = db.connect()
today = date.today()

st.subheader("Create your profile")
st.caption("No password: your profile is just a pseudonym and a few facts that set your sleep target.")
with st.form("new_profile", enter_to_submit=False):
    pseudonym = st.text_input("Pseudonym (never a real name)", max_chars=50)
    dob = st.date_input("Date of birth", None, min_value=date(1950, 1, 1), max_value=today)
    chronotypes = ["early", "neutral", "night_owl"]
    chronotype = st.selectbox("Chronotype", chronotypes, index=chronotypes.index("neutral"))
    target_min = ui.target_input()
    if st.form_submit_button("Create profile", type="primary"):
        if not pseudonym.strip():
            st.error("Pseudonym can't be empty.")
        elif dob is None:
            st.error("Enter your date of birth.")
        elif problem := ui.target_problem(conn, dob, target_min, today):
            st.error(problem)
        else:
            try:
                student_id = db.create_student(conn, pseudonym.strip(), dob, chronotype, target_min)
            except mysql.connector.Error as e:
                st.error(ui.explain(e, duplicate="That pseudonym is already taken."))
            else:
                st.session_state["student_id"] = student_id
                ui.leave(conn, "pages/2_Schedule_and_profile.py")  # next: add your classes

existing = ui.profiles(conn)
if existing:
    st.subheader("Continue as an existing profile")
    c1, c2 = st.columns([4, 1])
    pick = c1.selectbox("Profile", list(existing), format_func=existing.get, label_visibility="collapsed")
    if c2.button("Continue"):
        st.session_state["student_id"] = pick
        ui.leave(conn, "Today.py")

conn.close()
