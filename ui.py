"""Shared bits for the Streamlit pages: sidebar (student + day), profile form and checks, shared reads, formatting,
friendly DB errors."""
from datetime import date, datetime, time, timedelta

import streamlit as st

import db

DEMO_STUDENT = "Demo Student"
GET_STARTED = "pages/1_Get_started.py"


def profiles(conn):
    """{student_id: pseudonym} a visitor can pick: real (pilot) profiles plus the seeded demo student.
    The other simulated students exist only as the Insights cohort."""
    return {r["student_id"]: r["pseudonym"] for r in db.rows(
        conn, "SELECT student_id, pseudonym FROM Student WHERE data_source = 'pilot' OR pseudonym = %s"
              " ORDER BY pseudonym", (DEMO_STUDENT,))}


def leave(conn, page=None):
    """Close the page's connection, then st.switch_page(page), or st.rerun() with no page. Both stop the script
    before its own close, and an open connection's read snapshot holds metadata locks that block DROP DATABASE
    (reset_demo.py, the tests)."""
    conn.close()
    if page:
        st.switch_page(page)
    st.rerun()


def sidebar(conn):
    """Student selector + the day being viewed, shared by every page through session state.
    Returns (student_id, demo_date). With no student chosen yet, sends the visitor to Get started."""
    students = profiles(conn)
    ss = st.session_state
    if ss.get("student_id") not in students:  # first visit, a browser refresh, or the student no longer exists
        # A refresh starts a new session, so the choice is also kept in the URL (?student=<id>).
        from_url = next((i for i in students if str(i) == st.query_params.get("student")), None)
        if from_url is None:
            leave(conn, GET_STARTED)
        ss["student_id"] = from_url
    st.query_params["student"] = str(ss["student_id"])  # re-set every run: switching pages clears query params
    ss.setdefault("demo_date", date.today())
    # Plain keys hold the choice; widget keys are re-seeded each run because Streamlit drops
    # widget state when the user switches pages.
    ss["_student_id"], ss["_demo_date"] = ss["student_id"], ss["demo_date"]
    st.sidebar.selectbox("Student", list(students), format_func=students.get, key="_student_id",
                         on_change=lambda: ss.update(student_id=ss["_student_id"]))
    st.sidebar.date_input("View another day", key="_demo_date",
                          on_change=lambda: ss.update(demo_date=ss["_demo_date"]))
    return ss["student_id"], ss["demo_date"]


def age_on(dob, day):
    return day.year - dob.year - ((day.month, day.day) < (dob.month, dob.day))


def guideline(conn, age):
    """The Sleep_Guideline row covering `age`, or None."""
    found = db.rows(conn, "SELECT * FROM Sleep_Guideline WHERE %s BETWEEN min_age AND max_age", (age,))
    return found[0] if found else None


def band(g):
    return f"{fmt_hours(g['min_minutes'])} to {fmt_hours(g['max_minutes'])} hours" if g["max_minutes"] \
        else f"{fmt_hours(g['min_minutes'])} hours or more"


def profile_inputs(student, max_dob):
    """The profile inputs, prefilled from `student` (a Student row, or {} for a new profile); call inside a form.
    Returns (pseudonym, dob, chronotype, target_min). The target is entered in hours and returned in whole minutes,
    the unit Student.target_min stores."""
    pseudonym = st.text_input("Pseudonym (never a real name)", student.get("pseudonym", ""), max_chars=50)
    dob = st.date_input("Date of birth", student.get("dob"), min_value=date(1950, 1, 1), max_value=max_dob)
    chronotypes = ["early", "neutral", "night_owl"]
    chronotype = st.selectbox("Chronotype", chronotypes, index=chronotypes.index(student.get("chronotype", "neutral")))
    hours = st.number_input("Sleep target (hours)", 4.0, 12.0, student.get("target_min", 480) / 60, step=0.25)
    return pseudonym.strip(), dob, chronotype, round(hours * 60)


def profile_problem(conn, pseudonym, dob, target_min, day):
    """Why the profile from profile_inputs can't be saved, judged on `day`, or None if it is fine."""
    if not pseudonym:
        return "Pseudonym can't be empty."
    if dob is None:
        return "Enter your date of birth."
    age = age_on(dob, day)
    g = guideline(conn, age)
    if g is None:
        return f"No sleep guideline covers age {age} on {fmt_day(day)}."
    if target_min < g["min_minutes"] or (g["max_minutes"] and target_min > g["max_minutes"]):
        return (f"A {fmt_hours(target_min)}-hour target is outside the guideline for age {age}: {band(g)} "
                f"({g['source_name']}).")
    return None


def enrolled(conn, student_id):
    """The student's sections, by course code."""
    return db.rows(conn, "SELECT se.section_id, co.code, co.title, se.semester, se.section_code"
                         " FROM Enrollment e JOIN Section se ON se.section_id = e.section_id"
                         " JOIN Course co ON co.course_id = se.course_id WHERE e.student_id = %s ORDER BY co.code",
                   (student_id,))


def latest_alert(conn, student_id, day):
    """The student's latest Alert on or before `day`, with its rule name and campus resource, or None."""
    found = db.rows(conn, "SELECT a.wake_date, r.name AS rule_name, cr.name, cr.description, cr.url"
                          " FROM Alert a JOIN Alert_Rule r ON r.alert_rule_id = a.alert_rule_id"
                          " JOIN Campus_Resource cr ON cr.resource_id = r.resource_id WHERE a.student_id = %s"
                          " AND a.wake_date <= %s ORDER BY a.wake_date DESC, a.alert_id DESC LIMIT 1", (student_id, day))
    return found[0] if found else None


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


def fmt_hours(minutes):
    return f"{minutes / 60:g}"  # 420 -> "7", 450 -> "7.5"


# CHECK constraints a form can trip, in words a student understands.
_CHECKS = {
    "chk_morning_order": "Wake time must be after bedtime.",
    "chk_morning_in_bed": "Time in bed can't be more than 24 hours.",
    "chk_morning_sleep": "Minutes to fall asleep plus minutes awake can't exceed your time in bed.",
    "chk_meeting_times": "End time must be after start time.",
    "chk_meeting_dates": "The last class date can't be before the first.",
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
