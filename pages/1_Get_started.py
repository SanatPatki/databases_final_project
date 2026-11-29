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
    pseudonym, dob, chronotype, target_min = ui.profile_inputs({}, today)
    if st.form_submit_button("Create profile", type="primary"):
        if problem := ui.profile_problem(conn, pseudonym, dob, target_min, today):
            st.error(problem)
        else:
            try:
                student_id = db.create_student(conn, pseudonym, dob, chronotype, target_min)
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
