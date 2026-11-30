"""Shared bits for app.py and the pages: the signed-in student, leaving a page, profile form and checks, shared reads,
the steps of a day, small visuals, formatting, friendly DB errors."""
from datetime import datetime, time, timedelta
from html import escape
from pathlib import Path

import pandas as pd
import streamlit as st

import db

DEMO_STUDENT = "Demo Student"
STYLE = Path(__file__).resolve().parent / "style.css"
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


# The profile inputs, shared by the sign-up questions and Your profile. Call each one inside a form.
def pseudonym_input(value=""):
    return st.text_input("Pseudonym (never a real name)", value, max_chars=50).strip()


def dob_input(conn, day, value=None):
    """Limited to the ages Sleep_Guideline covers on `day`. Streamlit's year menu shows only 20 years, ending at
    max_value: with today as the limit it was 2007 to 2026, which left out most students. Older years can be typed."""
    (r,) = db.rows(conn, "SELECT CAST(%s AS DATE) - INTERVAL MAX(max_age) + 1 YEAR + INTERVAL 1 DAY AS oldest,"
                         " CAST(%s AS DATE) - INTERVAL MIN(min_age) YEAR AS youngest FROM Sleep_Guideline", (day, day))
    saved = [value] if value else []  # a saved date always stays selectable
    return st.date_input("Date of birth", value, min_value=min([r["oldest"], *saved]),
                         max_value=max([r["youngest"], *saved]), format=DATE_FORMAT)


def target_input(value=480):
    """Entered in hours, returned in whole minutes, the unit Student.target_min stores."""
    return round(60 * st.number_input("Sleep target (hours)", 4.0, 12.0, value / 60, step=0.25))


def name_problem(pseudonym):
    return None if pseudonym else "Pseudonym can't be empty."


def dob_problem(conn, dob, day):
    if dob is None:
        return "Enter your date of birth."
    age = age_on(dob, day)
    return None if guideline(conn, age) else f"No sleep guideline covers age {age} on {fmt_day(day)}."


def target_problem(conn, dob, target_min, day):
    """Needs a dob that passed dob_problem."""
    age = age_on(dob, day)
    g = guideline(conn, age)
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


def bar_chart(rows, name):
    """Horizontal bars that grow to their values. rows = [(label, value, accent)], drawn in that order from a shared
    zero line; negative values grow left. Drawn in HTML because Streamlit's charts can't animate in."""
    low, high = min(0, *(v for _, v, _ in rows)), max(0, *(v for _, v, _ in rows))
    span = (high - low) or 1
    zero = 100 * -low / span
    html = []
    for i, (label, value, accent) in enumerate(rows):
        start = f"right: {100 - zero:.2f}%" if value < 0 else f"left: {zero:.2f}%"
        kind = ("accent " if accent else "") + ("neg" if value < 0 else "")
        html.append(f'<div class="bar-row"><span>{escape(str(label))}</span><div class="bar-track">'
                    f'<u style="left: {zero:.2f}%"></u><div class="bar {kind}" style="{start}; '
                    f'width: {100 * abs(value) / span:.2f}%; --i: {i}"><b>{value:g}</b></div></div></div>')
    st.html(f'<div class="bars{" has-neg" if low < 0 else ""}" role="group" aria-label="{escape(name)}">'
            + "".join(html) + "</div>")


def week_chart(days, target_min):
    """Sleep per night against a dashed target line. days = [(date, sleep_min or None)]; None says so, with no bar."""
    top = max(target_min, *(m or 0 for _, m in days)) + 60  # room above the tallest bar for its label
    cols = "".join(
        f'<div class="day"><b>{fmt_min(m)}</b><i style="height: {100 * m / top:.2f}%; --i: {i}"></i></div>'
        if m is not None else '<div class="day"><span>No log</span></div>' for i, (_, m) in enumerate(days))
    names = "".join(f"<span>{d:%a}<br>{d:%m-%d}</span>" for d, _ in days)
    st.html(f'<div class="week" role="group" aria-label="Hours slept on each of the last seven nights">'
            f'<p><u></u>Target {fmt_hours(target_min)}h</p><div class="week-plot">{cols}'
            f'<u style="bottom: {100 * target_min / top:.2f}%"></u></div><div class="week-days">{names}</div></div>')


def result_table(df, labels):
    """A query result as a styled table. Each heading is a readable label over the SQL column name; values are shown
    as the query returned them, and long text (a list of students) folds away."""
    numeric = [pd.api.types.is_numeric_dtype(df[c]) for c in df.columns]

    def cell(v, is_num):
        if pd.isna(v):
            return '<td class="num">–</td>' if is_num else "<td>–</td>"
        if is_num:
            return f'<td class="num">{v:,.10g}</td>'
        text = escape(str(v))
        if len(text) > 60:
            text = f"<details><summary>Show all {text.count(',') + 1}</summary>{text}</details>"
        return f"<td>{text}</td>"

    head = "".join(f'<th scope="col"{" class=num" if n else ""}>{escape(labels.get(c, c.replace("_", " ")))}'
                   f"<code>{escape(c)}</code></th>" for c, n in zip(df.columns, numeric))
    body = "".join("<tr>" + "".join(cell(v, n) for v, n in zip(row, numeric)) + "</tr>"
                   for row in df.itertuples(index=False, name=None))
    st.html('<div class="result" role="region" aria-label="Query result" tabindex="0"><table>'
            f"<thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>")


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
