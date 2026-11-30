"""Rested | Your classes: the student's classes, meetings and exams, and the forms that add them. Step 2 of
setting up; Tonight's plan works back from what is here."""
from datetime import date, datetime, time, timedelta

import mysql.connector
import streamlit as st

import db
import ui

st.title("Your classes")

conn = db.connect()
ss = st.session_state
student_id, demo_date = ss["student_id"], ss["demo_date"]
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]  # ISO weekday d is DAYS[d - 1]
# The next step and the schedule tables sit above the forms but are filled in at the end of the script,
# so they already include whatever a form saved on this run.
next_step = st.container()
schedule = st.container()
class_tab, exam_tab = st.tabs(["Add a class", "Add an exam"])


def section_name(s):
    return f"{s['code']}-{s['section_code']} {s['title']} ({s['semester']})"


# ---------------------------------------------------------------- add a class
with class_tab:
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
        first = c2.date_input("First class", date(2026, 9, 9), format=ui.DATE_FORMAT)
        last = c3.date_input("Last class", date(2026, 12, 9), format=ui.DATE_FORMAT)
        st.caption("Sections are shared. If this section is already in Rested you join it as it is, with its meetings "
                   "and exams, and the days and times above are not used.")
        if st.form_submit_button("Add class", type="primary"):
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
                                "its meetings and exams. The days and times you typed were not used.")

    others = db.rows(conn,
                     "SELECT se.section_id, co.code, co.title, se.semester, se.section_code"
                     " FROM Section se JOIN Course co ON co.course_id = se.course_id"
                     " WHERE se.section_id NOT IN (SELECT section_id FROM Enrollment WHERE student_id = %s)"
                     " ORDER BY co.code, se.section_code", (student_id,))
    if others:
        st.markdown("Or join a section already in Rested:")
        with st.container(horizontal=True, vertical_alignment="center"):
            pick = st.selectbox("Join a section", others, format_func=section_name, label_visibility="collapsed")
            enroll = st.button("Enroll")
        if enroll:
            with db.transaction(conn) as cur:
                cur.execute("INSERT INTO Enrollment (student_id, section_id) VALUES (%s, %s)", (student_id, pick["section_id"]))
            ui.leave(conn)

# ---------------------------------------------------------------- add an exam
# ponytail: exams only in the app; Assessment also takes quiz/project/presentation (the simulated cohort uses them).
enrolled = ui.enrolled(conn, student_id)
with exam_tab:
    st.subheader("Add an exam")
    if not enrolled:
        st.caption("Add a class first.")
    else:
        with st.form("exam", enter_to_submit=False):
            section = st.selectbox("Section", enrolled, format_func=section_name)
            title = st.text_input("Title (optional)", max_chars=120, placeholder="Midterm")
            starts_at = st.datetime_input("Starts", datetime.combine(demo_date + timedelta(days=1), time(8, 0)),
                                          format=ui.DATE_FORMAT)
            points = st.number_input("Points possible", min_value=1.0, max_value=9999.0, value=100.0)
            if st.form_submit_button("Add exam", type="primary"):
                title = title.strip() or "Exam"
                try:
                    with db.transaction(conn) as cur:
                        cur.execute("INSERT INTO Assessment (section_id, assessment_type, title, starts_at, points_possible)"
                                    " VALUES (%s, 'exam', %s, %s, %s)", (section["section_id"], title, starts_at, points))
                    st.success(f"Added {section['code']} {title} on {ui.fmt_dt(starts_at)}.")
                except mysql.connector.Error as e:
                    st.error(ui.explain(e))

# ---------------------------------------------------------------- schedule (shown above the forms)
if enrolled:  # before the first class there is nothing to list, so the form comes first
    with schedule.container(border=True, key="card_schedule"):
        st.subheader("This semester")
        for s in enrolled:
            with st.container(horizontal=True, vertical_alignment="center"):
                st.markdown(section_name(s), width="stretch")
                remove = st.button(f"Remove {s['code']}-{s['section_code']}")
            if remove:
                with db.transaction(conn) as cur:
                    cur.execute("DELETE FROM Enrollment WHERE student_id = %s AND section_id = %s",
                                (student_id, s["section_id"]))
                ui.leave(conn)

        st.markdown("**Weekly meetings**")
        meetings = db.rows(conn,
                           "SELECT co.code, se.section_code, cm.weekday, cm.start_time, cm.end_time, cm.first_date,"
                           " cm.last_date FROM Enrollment e JOIN Class_Meeting cm ON cm.section_id = e.section_id"
                           " JOIN Section se ON se.section_id = e.section_id JOIN Course co ON co.course_id = se.course_id"
                           " WHERE e.student_id = %s ORDER BY cm.weekday, cm.start_time", (student_id,))
        if meetings:
            st.dataframe([{
                "Section": f"{m['code']}-{m['section_code']}", "Day": DAYS[m["weekday"] - 1],
                # TIME columns arrive as timedelta
                "Starts": ui.fmt_time(datetime.min + m["start_time"]), "Ends": ui.fmt_time(datetime.min + m["end_time"]),
                "From": ui.fmt_day(m["first_date"]), "Until": ui.fmt_day(m["last_date"]),
            } for m in meetings], hide_index=True)
        else:
            st.caption("No weekly meetings.")

        st.markdown("**Exams**")
        assessments = db.rows(conn,
                              "SELECT co.code, se.section_code, a.title, a.starts_at, a.points_possible"
                              " FROM Enrollment e JOIN Assessment a ON a.section_id = e.section_id"
                              " JOIN Section se ON se.section_id = e.section_id JOIN Course co ON co.course_id = se.course_id"
                              " WHERE e.student_id = %s ORDER BY a.starts_at", (student_id,))
        upcoming = [a for a in assessments if a["starts_at"].date() >= demo_date]
        past = [a for a in reversed(assessments) if a["starts_at"].date() < demo_date]  # most recent first
        if assessments:
            st.dataframe([{
                "When": when, "Section": f"{a['code']}-{a['section_code']}",
                "Title": a["title"], "Starts": ui.fmt_dt(a["starts_at"]), "Points": float(a["points_possible"]),
            } for when, group in (("Upcoming", upcoming), ("Past", past)) for a in group], hide_index=True)
        else:
            st.caption("No exams yet.")

with next_step:
    if not enrolled:
        ss["setting_up"] = True  # until Tonight's plan opens, so the steps stay up after the first class is added
    if ss.get("setting_up"):
        ui.setup_progress(("Done", False), ("Done", False) if enrolled else ("Next", True),
                          ("Ready", True) if enrolled else ("Needs a class", False))
    if enrolled:
        with st.container(key="cta_plan" if ss.get("setting_up") else "plan_link"):
            st.page_link("views/today.py", label="Done adding classes? See tonight's plan",
                         icon=":material/arrow_forward:")
    else:
        st.info("**Step 2 of 2: add the classes you're taking**, with their days and times, then your exams. "
                "Tonight's plan works back from tomorrow's first class or exam.")

conn.close()
