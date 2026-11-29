"""Rested | Schedule and profile: profile with guideline check, classes, meetings and assessments, and the forms that
add them."""
from datetime import date, datetime, time, timedelta

import mysql.connector
import pandas as pd
import streamlit as st

import db
import ui

st.set_page_config(page_title="Rested | Schedule and profile")
st.title("Schedule and profile")

conn = db.connect()
student_id, demo_date = ui.sidebar(conn)
(student,) = ui.rows(conn, "SELECT pseudonym, dob, chronotype, target_min FROM Student WHERE student_id = %s",
                     (student_id,))
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]  # ISO weekday d is DAYS[d - 1]
# The checklist and the schedule tables sit above the forms but are filled in at the end of the script,
# so they already include whatever a form saved on this run.
checklist = st.container()

# ---------------------------------------------------------------- profile
st.subheader("Profile")
age = ui.age_on(student["dob"], demo_date)
g = ui.guideline(conn, age)
if g:
    st.caption(f"Age {age} on {ui.fmt_day(demo_date)}: guideline {ui.band(g)} "
               f"([{g['source_name']}]({g['source_url']})).")
with st.form("profile", enter_to_submit=False):
    pseudonym = st.text_input("Pseudonym (never a real name)", student["pseudonym"], max_chars=50)
    dob = st.date_input("Date of birth", student["dob"], min_value=date(1950, 1, 1), max_value=demo_date)
    chronotypes = ["early", "neutral", "night_owl"]
    chronotype = st.selectbox("Chronotype", chronotypes, index=chronotypes.index(student["chronotype"]))
    target_min = ui.target_input(student["target_min"])
    if st.form_submit_button("Save profile"):
        if not pseudonym.strip():
            st.error("Pseudonym can't be empty.")
        elif problem := ui.target_problem(conn, dob, target_min, demo_date):
            st.error(problem)
        else:
            try:
                with db.transaction(conn) as cur:
                    cur.execute("UPDATE Student SET pseudonym = %s, dob = %s, chronotype = %s, target_min = %s"
                                " WHERE student_id = %s", (pseudonym.strip(), dob, chronotype, target_min, student_id))
                st.success("Profile saved.")
            except mysql.connector.Error as e:
                st.error(ui.explain(e, duplicate="That pseudonym is already taken."))

st.subheader("Classes")
schedule = st.container()

# ---------------------------------------------------------------- add a class
st.subheader("Add a class")
with st.form("class", enter_to_submit=False):
    c1, c2, c3 = st.columns([2, 3, 1])
    code = c1.text_input("Course code", max_chars=20, placeholder="CS 3200")
    title = c2.text_input("Course title", max_chars=120, placeholder="Database Design")
    section_code = c3.text_input("Section", "01", max_chars=10)
    days = st.multiselect("Days", range(1, 8), format_func=lambda d: DAYS[d - 1])
    c1, c2 = st.columns(2)
    start = c1.time_input("Start time", time(10, 0), step=300)
    end = c2.time_input("End time", time(11, 5), step=300)
    c1, c2, c3 = st.columns(3)
    semester = c1.text_input("Semester", "Fall 2026", max_chars=20)
    first = c2.date_input("First class", date(2026, 9, 9))
    last = c3.date_input("Last class", date(2026, 12, 9))
    st.caption("Sections are shared. If this section is already in Rested you join it as it is, with its meetings "
               "and assessments, and the days and times above are not used.")
    if st.form_submit_button("Add class"):
        code, title, section_code, semester = code.strip(), title.strip(), section_code.strip(), semester.strip()
        if not (code and title and section_code and semester):
            st.error("Fill in the course code, title, section and semester.")
        elif not days:
            st.error("Pick at least one day.")
        else:
            try:
                section_id, created = db.add_class(conn, student_id, code, title, semester, section_code, days,
                                                   start, end, first, last)
            except mysql.connector.Error as e:
                st.error(ui.explain(e, duplicate=f"You're already in {code}-{section_code} ({semester})."))
            else:
                if created:
                    st.success(f"Added {code}-{section_code}: {', '.join(DAYS[d - 1] for d in sorted(days))} "
                               f"{ui.fmt_time(start)} to {ui.fmt_time(end)}, {ui.fmt_day(first)} to {ui.fmt_day(last)}.")
                else:
                    st.info(f"{code}-{section_code} ({semester}) was already in Rested, so you joined it and inherited "
                            "its meetings and assessments. The days and times you typed were not used.")


def section_name(s):
    return f"{s['code']}-{s['section_code']} {s['title']} ({s['semester']})"


others = ui.rows(conn,
                 "SELECT se.section_id, co.code, co.title, se.semester, se.section_code"
                 " FROM Section se JOIN Course co ON co.course_id = se.course_id"
                 " WHERE se.section_id NOT IN (SELECT section_id FROM Enrollment WHERE student_id = %s)"
                 " ORDER BY co.code, se.section_code", (student_id,))
if others:
    st.markdown("Or join a section already in Rested:")
    c1, c2 = st.columns([4, 1])
    pick = c1.selectbox("Join a section", others, format_func=section_name, label_visibility="collapsed")
    if c2.button("Enroll"):
        with db.transaction(conn) as cur:
            cur.execute("INSERT INTO Enrollment (student_id, section_id) VALUES (%s, %s)", (student_id, pick["section_id"]))
        ui.leave(conn)

# ---------------------------------------------------------------- add an assessment
enrolled = ui.rows(conn,
                   "SELECT se.section_id, co.code, co.title, se.semester, se.section_code"
                   " FROM Enrollment e JOIN Section se ON se.section_id = e.section_id"
                   " JOIN Course co ON co.course_id = se.course_id WHERE e.student_id = %s ORDER BY co.code",
                   (student_id,))
st.subheader("Add an assessment")
if not enrolled:
    st.caption("Add a class first.")
else:
    with st.form("assessment", enter_to_submit=False):
        c1, c2 = st.columns([3, 2])
        section = c1.selectbox("Section", enrolled, format_func=section_name)
        kind = c2.selectbox("Type", ["exam", "quiz", "project", "presentation"])  # Assessment.assessment_type
        title = st.text_input("Title (optional)", max_chars=120, placeholder="Midterm")
        starts_at = st.datetime_input("Starts", datetime.combine(demo_date + timedelta(days=1), time(8, 0)))
        points = st.number_input("Points possible", min_value=1.0, max_value=9999.0, value=100.0)
        if st.form_submit_button("Add assessment"):
            title = title.strip() or kind.capitalize()
            try:
                with db.transaction(conn) as cur:
                    cur.execute("INSERT INTO Assessment (section_id, assessment_type, title, starts_at, points_possible)"
                                " VALUES (%s, %s, %s, %s, %s)", (section["section_id"], kind, title, starts_at, points))
                st.success(f"Added {section['code']} {title} ({kind}) on {ui.fmt_dt(starts_at)}.")
            except mysql.connector.Error as e:
                st.error(ui.explain(e))

# ---------------------------------------------------------------- schedule (shown above the forms)
with schedule:
    for s in enrolled:
        c1, c2 = st.columns([4, 1])
        c1.write(section_name(s))
        if c2.button(f"Remove {s['code']}-{s['section_code']}"):
            with db.transaction(conn) as cur:
                cur.execute("DELETE FROM Enrollment WHERE student_id = %s AND section_id = %s",
                            (student_id, s["section_id"]))
            ui.leave(conn)
    if not enrolled:
        st.caption("No classes yet.")

    st.markdown("**Weekly meetings**")
    meetings = ui.rows(conn,
                       "SELECT co.code, se.section_code, cm.weekday, cm.start_time, cm.end_time, cm.first_date,"
                       " cm.last_date FROM Enrollment e JOIN Class_Meeting cm ON cm.section_id = e.section_id"
                       " JOIN Section se ON se.section_id = e.section_id JOIN Course co ON co.course_id = se.course_id"
                       " WHERE e.student_id = %s ORDER BY cm.weekday, cm.start_time", (student_id,))
    if meetings:
        st.dataframe(pd.DataFrame([{
            "Section": f"{m['code']}-{m['section_code']}", "Day": DAYS[m["weekday"] - 1],
            # TIME columns arrive as timedelta
            "Starts": ui.fmt_time(datetime.min + m["start_time"]), "Ends": ui.fmt_time(datetime.min + m["end_time"]),
            "From": ui.fmt_day(m["first_date"]), "Until": ui.fmt_day(m["last_date"]),
        } for m in meetings]), hide_index=True)
    else:
        st.caption("No weekly meetings.")

    st.markdown("**Assessments**")
    assessments = ui.rows(conn,
                          "SELECT co.code, se.section_code, a.assessment_type, a.title, a.starts_at, a.points_possible"
                          " FROM Enrollment e JOIN Assessment a ON a.section_id = e.section_id"
                          " JOIN Section se ON se.section_id = e.section_id JOIN Course co ON co.course_id = se.course_id"
                          " WHERE e.student_id = %s ORDER BY a.starts_at", (student_id,))
    upcoming = [a for a in assessments if a["starts_at"].date() >= demo_date]
    past = [a for a in reversed(assessments) if a["starts_at"].date() < demo_date]  # most recent first
    if assessments:
        st.dataframe(pd.DataFrame([{
            "When": when, "Section": f"{a['code']}-{a['section_code']}", "Type": a["assessment_type"],
            "Title": a["title"], "Starts": ui.fmt_dt(a["starts_at"]), "Points": float(a["points_possible"]),
        } for when, group in (("Upcoming", upcoming), ("Past", past)) for a in group]), hide_index=True)
    else:
        st.caption("No assessments.")

with checklist:
    if not enrolled:
        st.info("**Set up your semester**\n\n1. Add your classes below.\n2. Add your exams, quizzes, projects and "
                "presentations.\n3. Open Today to see tonight's plan.")
        st.page_link("Today.py", label="Open Today")

conn.close()
