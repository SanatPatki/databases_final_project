"""Shared bits for the Streamlit pages: sidebar (student + demo date), read helper, formatting, friendly DB errors."""
from datetime import date, datetime, time, timedelta

import streamlit as st

DEMO_DATE = date(2026, 10, 20)
DEMO_STUDENT = "Demo Student"


def rows(conn, sql, params=()):
    cur = conn.cursor(dictionary=True)
    cur.execute(sql, params)
    out = cur.fetchall()
    cur.close()
    return out


def sidebar(conn):
    """Student selector + demo date, shared by every page through session state. Returns (student_id, demo_date)."""
    students = {r["student_id"]: r["pseudonym"]
                for r in rows(conn, "SELECT student_id, pseudonym FROM Student ORDER BY pseudonym")}
    if not students:
        st.error("No students in the database. Run `python scripts/reset_demo.py`.")
        st.stop()
    ss = st.session_state
    if ss.get("student_id") not in students:  # first visit, or the student no longer exists
        ss["student_id"] = next((i for i, name in students.items() if name == DEMO_STUDENT), next(iter(students)))
    ss.setdefault("demo_date", DEMO_DATE)
    # Plain keys hold the choice; widget keys are re-seeded each run because Streamlit drops
    # widget state when the user switches pages.
    ss["_student_id"], ss["_demo_date"] = ss["student_id"], ss["demo_date"]
    st.sidebar.selectbox("Student", list(students), format_func=students.get, key="_student_id",
                         on_change=lambda: ss.update(student_id=ss["_student_id"]))
    st.sidebar.date_input("Demo date", key="_demo_date", on_change=lambda: ss.update(demo_date=ss["_demo_date"]))
    return ss["student_id"], ss["demo_date"]


def evening_time(log_date, t):
    """Datetime of clock time t reported in the evening diary for log_date. The diary's day runs noon to noon
    (the same convention Q5 uses for bedtimes), so a time before noon is after midnight, on the next date."""
    return datetime.combine(log_date + timedelta(days=1) if t < time(12) else log_date, t)


def fmt_time(dt):
    return f"{dt.hour % 12 or 12}:{dt:%M} {'AM' if dt.hour < 12 else 'PM'}"


def fmt_day(d):
    return f"{d:%a %Y-%m-%d}"


def fmt_dt(dt):
    return f"{fmt_day(dt)} {fmt_time(dt)}"


def fmt_min(minutes):
    return f"{int(minutes) // 60}h {int(minutes) % 60}m"


# CHECK constraints a form can trip, in words a student understands.
_CHECKS = {
    "chk_morning_order": "Wake time must be after bedtime.",
    "chk_morning_in_bed": "Time in bed can't be more than 24 hours.",
    "chk_morning_sleep": "Minutes to fall asleep plus minutes awake can't exceed your time in bed.",
}


def explain(err, duplicate="That was already saved, so nothing changed."):
    """Friendly text for a mysql.connector.Error raised by a write."""
    if err.errno == 1062:                    # duplicate key
        return duplicate
    if err.errno == 1644:                    # SIGNAL from a trigger: its message is already readable
        return f"Not saved: {err.msg}."
    if err.errno == 3819:                    # CHECK constraint
        return next((text for name, text in _CHECKS.items() if name in err.msg), f"Not saved: {err.msg}")
    return f"Not saved: {err.msg}"
