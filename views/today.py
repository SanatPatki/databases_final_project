"""Rested | Today: the day's steps, tonight's bedtime and how it was worked out, last night, and the last seven nights."""
from datetime import datetime, timedelta

import altair as alt
import pandas as pd
import streamlit as st

import db
import ui

conn = db.connect()  # one connection per rerun, so every refresh reads the latest committed rows
ss = st.session_state
student_id, demo_date = ss["student_id"], ss["demo_date"]
tomorrow = demo_date + timedelta(days=1)

ui.day_header("Tonight's plan", demo_date)
steps_slot = st.container()  # filled at the end of the script, so it includes a plan saved on this run

(student,) = db.rows(conn, "SELECT target_min FROM Student WHERE student_id = %s", (student_id,))
start = demo_date - timedelta(days=6)
nights = {r["log_date"]: r for r in db.rows(
    conn, "SELECT log_date, sleep_min, shortfall_min FROM v_nightly_sleep"
          " WHERE student_id = %s AND log_date BETWEEN %s AND %s", (student_id, start, demo_date))}
morning = ui.day_steps(conn, student_id, demo_date)[0]

left, right = st.columns([2, 1], gap="small")

# ---------------------------------------------------------------- tonight's plan
with left.container(border=True, key="card_plan", height="stretch"):
    nxt = db.next_commitment(conn, student_id, demo_date)
    has_classes = ui.enrolled(conn, student_id)
    if has_classes:
        ss.pop("setting_up", None)  # reached the plan: Your classes stops showing the setup steps
    if not has_classes:
        commitment_at = preferred_wake = None
        st.info("No classes yet. Tonight's plan works back from tomorrow's first class or exam.")
        with st.container(key="cta_classes"):
            st.page_link("views/classes.py", label="Add your classes", icon=":material/arrow_forward:")
    elif nxt:
        commitment_at, preferred_wake = nxt["commitment_at"], None
    else:
        commitment_at = None
        st.info(f"Free morning: no class or exam on {ui.fmt_day(tomorrow)}.")
        wake_t = st.time_input("Preferred wake time", value=None, step=300)
        preferred_wake = datetime.combine(tomorrow, wake_t) if wake_t else None

    if commitment_at or preferred_wake:
        plan = ui.plan_for(conn, student_id, commitment_at, preferred_wake)
        with st.container(key="bedtime", gap="xsmall"):
            st.metric("Suggested bedtime", ui.fmt_time(plan["bedtime"]))
            st.caption(ui.fmt_day(plan["bedtime"]))
        ui.plan_bar(plan, commitment_at)
        c1, c2 = st.columns(2)
        c1.metric("Wake time", ui.fmt_time(plan["wake_at"]))
        c1.caption(ui.fmt_day(plan["wake_at"]))
        if nxt:
            c2.metric("Next commitment", ui.fmt_time(commitment_at))
            c2.caption(f"{ui.fmt_day(commitment_at)} · {nxt['label']}")
        else:
            c2.metric("Next commitment", "Free morning")
            c2.caption(ui.fmt_day(tomorrow))
        # One primary action at a time: while last night is still to be logged, that link is the primary one.
        if st.button("Save tonight's plan", type="secondary" if morning["is_next"] else "primary"):
            rec = db.save_recommendation(conn, student_id, demo_date, commitment_at=commitment_at,
                                         preferred_wake=preferred_wake)
            st.success(f"Saved: bedtime {ui.fmt_dt(rec['suggested_bedtime'])}.")
            ui.next_link(ui.day_steps(conn, student_id, demo_date))
        st.caption("Planning assumption: wake 60 minutes before the first commitment; night owls wind down 15 minutes "
                   "earlier. Not medical advice.")
    elif has_classes:
        st.caption("Pick a preferred wake time to calculate a bedtime.")

# ---------------------------------------------------------------- last night
with right.container(border=True, key="card_night", height="stretch"):
    st.subheader("Last night", anchor=False)
    last = nights.get(demo_date)
    ui.ring(last["sleep_min"] if last else None, student["target_min"])
    if morning["is_next"]:
        with st.container(key="cta_morning", horizontal_alignment="center"):
            st.page_link(morning["page"], label="Log last night", query_params=morning["query"])

# ---------------------------------------------------------------- saved plans
history = db.rows(conn,
                  "SELECT calculated_at, target_night, commitment_at, wake_at, suggested_bedtime"
                  " FROM Bedtime_Recommendation WHERE student_id = %s ORDER BY recommendation_id DESC",
                  (student_id,))
with st.expander("Saved plans"):
    if history:
        st.dataframe([{
            "Calculated": ui.fmt_dt(r["calculated_at"]),
            "Night of": ui.fmt_day(r["target_night"]),
            "Commitment": ui.fmt_dt(r["commitment_at"]) if r["commitment_at"] else "Free morning",
            "Wake": ui.fmt_dt(r["wake_at"]),
            "Bedtime": ui.fmt_dt(r["suggested_bedtime"]),
        } for r in history], hide_index=True)
    else:
        st.caption("No saved plans yet.")


# ---------------------------------------------------------------- last seven nights
def week_chart(days):
    """Sleep as bars against a dashed target line. A night that wasn't logged says so and has no bar."""
    df = pd.DataFrame([{
        "Wake date": f"{d:%a %m-%d}", "hours": nights[d]["sleep_min"] / 60 if d in nights else None,
        "Asleep": ui.fmt_min(nights[d]["sleep_min"]) if d in nights else "No log",
    } for d in days])
    target_h = student["target_min"] / 60
    top = max(target_h, df["hours"].max()) + 1
    # An explicit domain: each layer filters its rows, so the order can't be left to whichever rows come first.
    x = alt.X("Wake date:N", scale=alt.Scale(domain=list(df["Wake date"])), sort=None, title=None,
              axis=alt.Axis(labelAngle=0, ticks=False))
    base = alt.Chart(df).encode(x=x, tooltip=["Wake date:N", "Asleep:N"])
    bars = base.transform_filter("isValid(datum.hours)").mark_bar(
        size=24, color=ui.BLUE, cornerRadiusTopLeft=4, cornerRadiusTopRight=4).encode(
        y=alt.Y("hours:Q", title=None, axis=None, scale=alt.Scale(domain=[0, top])))
    labels = base.transform_filter("isValid(datum.hours)").mark_text(dy=-10, color=ui.INK, fontSize=14).encode(
        y="hours:Q", text="Asleep:N")
    gaps = base.transform_filter("!isValid(datum.hours)").mark_text(dy=-10, color=ui.MUTED, fontSize=14).encode(
        y=alt.datum(0), text="Asleep:N")
    target = alt.Chart(pd.DataFrame({"hours": [target_h], "label": [f"Target {target_h:g}h"]}))
    line = target.mark_rule(color=ui.MUTED, strokeDash=[6, 4], strokeWidth=2).encode(y="hours:Q")
    line_label = target.mark_text(align="left", dx=4, dy=-10, color=ui.MUTED, fontSize=14).encode(
        x=alt.value(0), y="hours:Q", text="label:N")
    return (bars + labels + gaps + line + line_label).properties(
        height=240, background="transparent")  # not interactive, so scrolling over it can't zoom it


with st.container(border=True, key="card_week"):
    st.subheader("Last seven nights", anchor=False)
    days = [start + timedelta(days=i) for i in range(7)]
    if nights:
        with st.container(key="week_stats"):
            c1, c2 = st.columns(2)
            c1.metric("Observed shortfall",
                      f"{ui.fmt_min(sum(n['shortfall_min'] for n in nights.values()))} below target")
            c2.metric("Logged nights", f"{len(nights)} of 7")
        st.altair_chart(week_chart(days), alt="Hours slept on each of the last seven nights against the target")
        missing = [d for d in days if d not in nights]
        if missing:
            st.caption("Not logged: " + ", ".join(f"{d:%a %m-%d}" for d in missing))
    else:
        st.page_link("views/sleep_diary.py", label="No nights logged this week yet. Log last night's sleep",
                     icon=":material/arrow_forward:")

# ---------------------------------------------------------------- latest alert
a = ui.latest_alert(conn, student_id, demo_date)
st.subheader("Latest alert", anchor=False)
if a:
    st.warning(f"**{a['rule_name']}** (wake date {ui.fmt_day(a['wake_date'])}). Several short nights in a row "
               f"are hard. Support is available: [{a['name']}]({a['url']}). {a['description']}",
               icon=":material/warning:")
else:
    st.caption("No alerts.")

with steps_slot:
    ui.show_steps(ui.day_steps(conn, student_id, demo_date))

conn.close()
