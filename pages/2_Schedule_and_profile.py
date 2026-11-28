"""Rested | Schedule and profile: profile with guideline check, section enrollments, meetings, assessments, add an exam."""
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


def age_on(dob, day):
    return day.year - dob.year - ((day.month, day.day) < (dob.month, dob.day))


def guideline(age):
    """The Sleep_Guideline row covering `age`, or None."""
    found = ui.rows(conn, "SELECT * FROM Sleep_Guideline WHERE %s BETWEEN min_age AND max_age", (age,))
    return found[0] if found else None


def band(g):
    return f"{ui.fmt_min(g['min_minutes'])} to {ui.fmt_min(g['max_minutes'])}" if g["max_minutes"] \
        else f"{ui.fmt_min(g['min_minutes'])} or more"


def band_minutes(g):
    """The same band in the sleep-target input's unit."""
    return f"{g['min_minutes']}-{g['max_minutes']} minutes" if g["max_minutes"] else f"{g['min_minutes']}+ minutes"


# ---------------------------------------------------------------- profile
st.subheader("Profile")
age = age_on(student["dob"], demo_date)
g = guideline(age)
if g:
    st.caption(f"Age {age} on {ui.fmt_day(demo_date)}: guideline {band(g)}, so a target of {band_minutes(g)} "
               f"([{g['source_name']}]({g['source_url']})).")
with st.form("profile", enter_to_submit=False):
    pseudonym = st.text_input("Pseudonym (never a real name)", student["pseudonym"], max_chars=50)
    dob = st.date_input("Date of birth", student["dob"], min_value=date(1950, 1, 1), max_value=demo_date)
    chronotypes = ["early", "neutral", "night_owl"]
    chronotype = st.selectbox("Chronotype", chronotypes, index=chronotypes.index(student["chronotype"]))
    target_min = st.number_input("Sleep target (minutes)", 240, 720, int(student["target_min"]), step=15)
    if st.form_submit_button("Save profile"):
        age = age_on(dob, demo_date)
        g = guideline(age)
        if not pseudonym.strip():
            st.error("Pseudonym can't be empty.")
        elif g is None:
            st.error(f"No sleep guideline covers age {age} on {ui.fmt_day(demo_date)}.")
        elif target_min < g["min_minutes"] or (g["max_minutes"] and target_min > g["max_minutes"]):
            st.error(f"A {ui.fmt_min(target_min)} target is outside the guideline for age {age}: {band(g)} "
                     f"({g['source_name']}).")
        else:
            try:
                with db.transaction(conn) as cur:
                    cur.execute("UPDATE Student SET pseudonym = %s, dob = %s, chronotype = %s, target_min = %s"
                                " WHERE student_id = %s", (pseudonym.strip(), dob, chronotype, target_min, student_id))
                st.success("Profile saved.")
            except mysql.connector.Error as e:
                st.error(ui.explain(e, duplicate="That pseudonym is already taken."))

# ---------------------------------------------------------------- enrollments
st.subheader("Section enrollments")
enrolled = ui.rows(conn,
                   "SELECT se.section_id, co.code, co.title, se.semester, se.section_code"
                   " FROM Enrollment e JOIN Section se ON se.section_id = e.section_id"
                   " JOIN Course co ON co.course_id = se.course_id WHERE e.student_id = %s ORDER BY co.code",
                   (student_id,))


def section_name(s):
    return f"{s['code']}-{s['section_code']} {s['title']} ({s['semester']})"


for s in enrolled:
    c1, c2 = st.columns([4, 1])
    c1.write(section_name(s))
    if c2.button(f"Remove {s['code']}-{s['section_code']}"):
        with db.transaction(conn) as cur:
            cur.execute("DELETE FROM Enrollment WHERE student_id = %s AND section_id = %s", (student_id, s["section_id"]))
        st.rerun()
if not enrolled:
    st.caption("Not enrolled in any section.")
others = ui.rows(conn,
                 "SELECT se.section_id, co.code, co.title, se.semester, se.section_code"
                 " FROM Section se JOIN Course co ON co.course_id = se.course_id"
                 " WHERE se.section_id NOT IN (SELECT section_id FROM Enrollment WHERE student_id = %s)"
                 " ORDER BY co.code, se.section_code", (student_id,))
if others:
    c1, c2 = st.columns([4, 1])
    pick = c1.selectbox("Add a section", others, format_func=section_name, label_visibility="collapsed")
    if c2.button("Enroll"):
        with db.transaction(conn) as cur:
            cur.execute("INSERT INTO Enrollment (student_id, section_id) VALUES (%s, %s)", (student_id, pick["section_id"]))
        st.rerun()

# ---------------------------------------------------------------- add an exam
if enrolled:
    st.subheader("Add an exam")
    with st.form("exam", enter_to_submit=False):
        section = st.selectbox("Section", enrolled, format_func=section_name)
        title = st.text_input("Title", "Exam", max_chars=120)
        starts_at = st.datetime_input("Starts", datetime.combine(demo_date + timedelta(days=1), time(8, 0)))
        points = st.number_input("Points possible", min_value=1.0, max_value=9999.0, value=100.0)
        if st.form_submit_button("Add exam"):
            try:
                with db.transaction(conn) as cur:
                    cur.execute("INSERT INTO Assessment (section_id, assessment_type, title, starts_at, points_possible)"
                                " VALUES (%s, 'exam', %s, %s, %s)", (section["section_id"], title.strip() or "Exam",
                                                                       starts_at, points))
                st.success(f"Added {section['code']} {title} on {ui.fmt_dt(starts_at)}.")
            except mysql.connector.Error as e:
                st.error(ui.explain(e))

# ---------------------------------------------------------------- schedule
st.subheader("Weekly meetings")
DAYS = ["", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
meetings = ui.rows(conn,
                   "SELECT co.code, se.section_code, cm.weekday, cm.start_time, cm.end_time, cm.first_date, cm.last_date"
                   " FROM Enrollment e JOIN Class_Meeting cm ON cm.section_id = e.section_id"
                   " JOIN Section se ON se.section_id = e.section_id JOIN Course co ON co.course_id = se.course_id"
                   " WHERE e.student_id = %s ORDER BY cm.weekday, cm.start_time", (student_id,))
if meetings:
    st.dataframe(pd.DataFrame([{
        "Section": f"{m['code']}-{m['section_code']}", "Day": DAYS[m["weekday"]],
        # TIME columns arrive as timedelta
        "Starts": ui.fmt_time(datetime.min + m["start_time"]), "Ends": ui.fmt_time(datetime.min + m["end_time"]),
        "From": ui.fmt_day(m["first_date"]), "Until": ui.fmt_day(m["last_date"]),
    } for m in meetings]), hide_index=True)
else:
    st.caption("No weekly meetings.")

st.subheader("Assessments")
assessments = ui.rows(conn,
                      "SELECT co.code, se.section_code, a.assessment_type, a.title, a.starts_at, a.points_possible"
                      " FROM Enrollment e JOIN Assessment a ON a.section_id = e.section_id"
                      " JOIN Section se ON se.section_id = e.section_id JOIN Course co ON co.course_id = se.course_id"
                      " WHERE e.student_id = %s ORDER BY a.starts_at", (student_id,))
if assessments:
    st.dataframe(pd.DataFrame([{
        "Section": f"{a['code']}-{a['section_code']}", "Type": a["assessment_type"], "Title": a["title"],
        "Starts": ui.fmt_dt(a["starts_at"]), "Points": float(a["points_possible"]),
    } for a in assessments]), hide_index=True)
else:
    st.caption("No assessments.")

conn.close()
