"""Rested | Get started / Your profile: create a profile or continue as an existing one; once signed in, edit it or
switch to another. Sleep targets are checked against Sleep_Guideline for the student's age."""
from datetime import date

import mysql.connector
import streamlit as st

import db
import ui

ss = st.session_state
conn = db.connect()
today = date.today()
student_id = ss.get("student_id")

if student_id is None:
    st.title("Get started")
    st.markdown("Rested plans a bedtime around your classes and exams.")
    ui.setup_progress(("Next", True), ("To do", False), ("Needs a class", False))
    left, right = st.columns([3, 2], gap="medium")
    left.markdown("**Step 1 of 2:** create a profile. Next you'll add your classes.")
    student = {}
else:
    st.title("Your profile")
    (student,) = db.rows(conn, "SELECT pseudonym, dob, chronotype, target_min FROM Student WHERE student_id = %s",
                         (student_id,))
    age = ui.age_on(student["dob"], today)
    if g := ui.guideline(conn, age):
        st.caption(f"Age {age}: the guideline is {ui.band(g)} a night ([{g['source_name']}]({g['source_url']})).")
    left = st.container()  # after the heading; the form goes here

with left.form("profile", enter_to_submit=False):
    pseudonym, dob, chronotype, target_min = ui.profile_inputs(student, today)
    if st.form_submit_button("Save profile" if student else "Create profile", type="primary"):
        if problem := ui.profile_problem(conn, pseudonym, dob, target_min, today):
            st.error(problem)
        else:
            try:
                if student:
                    with db.transaction(conn) as cur:
                        cur.execute("UPDATE Student SET pseudonym = %s, dob = %s, chronotype = %s, target_min = %s"
                                    " WHERE student_id = %s", (pseudonym, dob, chronotype, target_min, student_id))
                    st.success("Profile saved.")
                else:
                    ss["student_id"] = db.create_student(conn, pseudonym, dob, chronotype, target_min)
                    ui.leave(conn, "views/classes.py")  # step 2
            except mysql.connector.Error as e:
                st.error(ui.explain(e, duplicate="That pseudonym is already taken."))

if student_id is None:
    with right:
        if existing := ui.profiles(conn):
            st.subheader("Already have a profile?")
            with st.container(horizontal=True, vertical_alignment="center"):
                pick = st.selectbox("Profile", list(existing), format_func=existing.get, label_visibility="collapsed")
                go = st.button("Continue")
            if go:
                ss["student_id"] = pick
                ui.leave(conn, "views/today.py" if ui.enrolled(conn, pick) else "views/classes.py")
else:
    st.divider()
    if st.button(f"Not {student['pseudonym']}? Switch profile"):
        ss["student_id"] = None
        ss.pop("setting_up", None)
        st.query_params.clear()  # or app.py would sign the same student back in from ?student=
        ui.leave(conn)

conn.close()
