"""Shared bits for app.py and the pages: the signed-in student, leaving a page, profile form and checks, shared reads,
the steps of a day, small visuals, formatting, friendly DB errors."""
from datetime import date, datetime, time, timedelta
from pathlib import Path

import streamlit as st

import db

DEMO_STUDENT = "Demo Student"
STYLE = Path(__file__).resolve().parent / "style.css"
BLUE, GREY, MUTED, INK = "#4C8DF6", "#718196", "#A3AFBD", "#F3F6FA"  # chart marks and text; also in style.css
DATE_FORMAT = "MM/DD/YYYY"  # every date and datetime input
CHRONOTYPES = {"early": "Early bird", "neutral": "In between", "night_owl": "Night owl"}  # Student.chronotype


def profiles(conn):
    """{student_id: pseudonym} a visitor can pick: real (pilot) profiles plus the seeded demo student.
    The other simulated students exist only as the Insights cohort."""
    return {r["student_id"]: r["pseudonym"] for r in db.rows(
        conn, "SELECT student_id, pseudonym FROM Student WHERE data_source = 'pilot' OR pseudonym = %s"
              " ORDER BY pseudonym", (DEMO_STUDENT,))}


def current_student(conn):
    """The signed-in student_id, or None for a visitor without a profile. Kept in session state and, because a
    browser refresh starts a new session, in the URL as ?student=<id>."""
    ss = st.session_state
    students = profiles(conn)
    if ss.get("student_id") not in students:  # first visit, a refresh, a switch, or the student no longer exists
        ss["student_id"] = next((i for i in students if str(i) == st.query_params.get("student")), None)
    if ss["student_id"] is None:
        st.query_params.clear()
    else:
        st.query_params["student"] = str(ss["student_id"])  # re-set every run: switching pages clears query params
    return ss["student_id"]


def leave(conn, page=None):
    """Close the page's connection, then st.switch_page(page), or st.rerun() with no page. Both stop the script
    before its own close, and an open connection's read snapshot holds metadata locks that block DROP DATABASE
    (reset_demo.py, the tests)."""
    conn.close()
    if page:
        st.switch_page(page)
    st.rerun()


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
    dob = st.date_input("Date of birth", student.get("dob"), min_value=date(1950, 1, 1), max_value=max_dob,
                        format=DATE_FORMAT)
    chronotype = st.selectbox("Chronotype", list(CHRONOTYPES), list(CHRONOTYPES).index(student.get("chronotype", "neutral")),
                              format_func=CHRONOTYPES.get, help="When you'd naturally fall asleep if nothing got in the way.")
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


# ---------------------------------------------------------------- tonight's plan and the steps of a day

def plan_for(conn, student_id, commitment_at=None, preferred_wake=None):
    """Tonight's plan without saving it: wake_at, bedtime and the minutes behind them. Pass commitment_at or, on a
    free morning, preferred_wake. Same arithmetic as db.save_recommendation, through the same SQL functions."""
    (plan,) = db.rows(conn,
                      "SELECT COALESCE(CAST(%s AS DATETIME) - INTERVAL fn_wake_buffer_min() MINUTE,"
                      "  CAST(%s AS DATETIME)) AS wake_at,"
                      " fn_suggest_bedtime(COALESCE(CAST(%s AS DATETIME),"
                      "  CAST(%s AS DATETIME) + INTERVAL fn_wake_buffer_min() MINUTE), target_min, chronotype) AS bedtime,"
                      " target_min, fn_wake_buffer_min() AS buffer_min, fn_winddown_min(chronotype) AS winddown_min"
                      " FROM Student WHERE student_id = %s",
                      (commitment_at, preferred_wake, commitment_at, preferred_wake, student_id))
    return plan


def _plan_status(conn, student_id, day):
    if not enrolled(conn, student_id):
        return "Needs a class"
    saved = db.rows(conn, "SELECT commitment_at, wake_at, suggested_bedtime FROM Bedtime_Recommendation"
                          " WHERE student_id = %s AND target_night = %s ORDER BY recommendation_id DESC LIMIT 1",
                    (student_id, day))
    if not saved:
        return "To do"
    saved = saved[0]
    nxt = db.next_commitment(conn, student_id, day)
    commitment_at = nxt["commitment_at"] if nxt else None
    if commitment_at != saved["commitment_at"]:
        return "Plan changed"
    # On a free morning, recalculate from the wake time that was saved.
    now = plan_for(conn, student_id, commitment_at, None if commitment_at else saved["wake_at"])
    same = (now["wake_at"], now["bedtime"]) == (saved["wake_at"], saved["suggested_bedtime"])
    return "Done" if same else "Plan changed"


def day_steps(conn, student_id, day):
    """The three steps of `day` in order, each a dict: when, label, status, page, query (the Sleep diary tab to open)
    and is_next. They only guide: any step can be opened at any time. Reads what is saved and writes nothing."""
    kinds = {r["kind"] for r in db.rows(conn, "SELECT kind FROM Checkin WHERE student_id = %s AND log_date = %s",
                                        (student_id, day))}
    (latest,) = db.rows(conn, "SELECT MAX(log_date) AS d FROM Checkin WHERE student_id = %s AND kind = 'morning'",
                        (student_id,))
    # Mornings go in date order (trigger), so a gap before the latest one can't be filled any more.
    morning = "Done" if "morning" in kinds else "Missed" if latest["d"] and latest["d"] > day else "To do"
    plan = _plan_status(conn, student_id, day)
    steps = [
        dict(when="Morning", label="Log last night", status=morning, page="views/sleep_diary.py",
             query={"diary": "Morning"}),
        dict(when="Any time", label="Save tonight's plan", status=plan, query=None,
             page="views/classes.py" if plan == "Needs a class" else "views/today.py"),
        dict(when="Evening", label="Log your evening", status="Done" if "evening" in kinds else "To do",
             page="views/sleep_diary.py", query={"diary": "Evening"}),
    ]
    upcoming = next((s for s in steps if s["status"] not in ("Done", "Missed")), None)
    for s in steps:
        s["is_next"] = s is upcoming
        if s["is_next"] and s["status"] == "To do":
            s["status"] = "Next"
    return steps


def show_steps(steps):
    for n, (col, s) in enumerate(zip(st.columns(3, gap="small"), steps), 1):
        with col.container(border=True, key=f"step_{'next' if s['is_next'] else 'other'}_{n}", gap=None):
            st.caption(f"{n} · {s['when']}")
            st.page_link(s["page"], label=s["label"], query_params=s["query"])
            st.caption(s["status"])


def next_link(steps):
    """After a save: a link to the step that comes next, or a line saying the day is finished."""
    upcoming = next((s for s in steps if s["is_next"]), None)
    if upcoming:
        with st.container(key="cta_next"):
            label = "add your classes" if upcoming["status"] == "Needs a class" \
                else upcoming["label"][0].lower() + upcoming["label"][1:]
            st.page_link(upcoming["page"], label=f"Next: {label}", query_params=upcoming["query"])
    elif all(s["status"] == "Done" for s in steps):
        st.markdown("**All three steps are done.**")
    else:
        st.markdown("**Nothing left to do for this day.**")


def setup_progress(profile, classes, plan):
    """Where a new student is in setting up. Each argument is (status, whether it is the current step)."""
    names = ("1. Your profile", "2. Your classes", "Then: tonight's plan")
    for n, (col, name, (status, current)) in enumerate(zip(st.columns(3, gap="small"), names,
                                                           (profile, classes, plan)), 1):
        with col.container(border=True, key=f"setup_{'next' if current else 'other'}_{n}", gap=None):
            st.markdown(f"**{name}**")
            st.caption(status)


# ---------------------------------------------------------------- page pieces

def day_header(title, day):
    """Page title with the day being viewed beside it."""
    with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
        st.title(title, width="content")
        st.markdown(f"Viewing **{fmt_day(day)}**", width="content")


def ring(sleep_min, target_min):
    """Sleep as a share of the target; sleep_min None = not logged, which is never drawn as 0%."""
    # Drawn in CSS: st.html strips <svg>. The text beside the arc says the same thing, so nothing depends on it.
    if sleep_min is None:
        st.html('<div class="ring empty">Not logged</div>')
        return
    slept = 100 * sleep_min / target_min
    st.html(f'<div class="ring" style="--slept: {min(slept, 100):.1f}%">'
            f'<strong>{fmt_min(sleep_min)}</strong>asleep</div>'
            f'<p class="ring-note"><strong>{slept:.0f}% of target</strong><br>{sleep_min} of {target_min} minutes</p>')


def plan_bar(plan, commitment):
    """How the bedtime was worked out, as one bar: wind-down, sleep target, then (before a commitment) the buffer."""
    parts = [("", plan["winddown_min"], f"{plan['winddown_min']} min wind-down"),
             ("sleep", plan["target_min"], f"{fmt_hours(plan['target_min'])}h sleep target")]
    if commitment:
        parts.append(("", plan["buffer_min"], f"{plan['buffer_min']} min"))
    st.html('<div class="plan-bar">' + "".join(
        f'<div class="{name}" style="flex: {minutes} 1 0">{label}<i></i></div>'
        for name, minutes, label in parts if minutes) + "</div>")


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
