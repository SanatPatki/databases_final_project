"""Rested | Today: tomorrow's first commitment, tonight's bedtime, and how the last seven nights went."""
from datetime import datetime, timedelta

import pandas as pd
import streamlit as st

import db
import ui

st.set_page_config(page_title="Rested | Today")
st.title("Today")

conn = db.connect()  # one connection per rerun, so every refresh reads the latest committed rows
student_id, demo_date = ui.sidebar(conn)
tomorrow = demo_date + timedelta(days=1)

# ---------------------------------------------------------------- tonight's plan
st.subheader("Tonight's plan")
nxt = db.next_commitment(conn, student_id, demo_date)
has_classes = ui.rows(conn, "SELECT 1 FROM Enrollment WHERE student_id = %s LIMIT 1", (student_id,))
if not has_classes:
    commitment_at = preferred_wake = None
    st.info("No classes yet. Tonight's plan works back from tomorrow's first class or exam.")
    st.page_link("pages/2_Schedule_and_profile.py", label="Add your classes")
elif nxt:
    commitment_at, preferred_wake = nxt["commitment_at"], None
else:
    commitment_at = None
    st.info(f"Free morning: no class or assessment on {ui.fmt_day(tomorrow)}.")
    wake_t = st.time_input("Preferred wake time", value=None, step=300)
    preferred_wake = datetime.combine(tomorrow, wake_t) if wake_t else None

if commitment_at or preferred_wake:
    # Same arithmetic as db.save_recommendation, through the same SQL functions.
    (plan,) = ui.rows(conn,
                      "SELECT COALESCE(CAST(%s AS DATETIME) - INTERVAL fn_wake_buffer_min() MINUTE,"
                      "  CAST(%s AS DATETIME)) AS wake_at,"
                      " fn_suggest_bedtime(COALESCE(CAST(%s AS DATETIME),"
                      "  CAST(%s AS DATETIME) + INTERVAL fn_wake_buffer_min() MINUTE), target_min, chronotype) AS bedtime"
                      " FROM Student WHERE student_id = %s",
                      (commitment_at, preferred_wake, commitment_at, preferred_wake, student_id))
    c1, c2, c3 = st.columns(3)
    if nxt:
        c1.metric("Next commitment", ui.fmt_time(commitment_at))
        c1.caption(f"{ui.fmt_day(commitment_at)} · {nxt['label']}")
    else:
        c1.metric("Next commitment", "Free morning")
        c1.caption(ui.fmt_day(tomorrow))
    c2.metric("Wake time", ui.fmt_time(plan["wake_at"]))
    c2.caption(ui.fmt_day(plan["wake_at"]))
    c3.metric("Suggested bedtime", ui.fmt_time(plan["bedtime"]))
    c3.caption(ui.fmt_day(plan["bedtime"]))
    st.caption("Planning assumption: wake 60 minutes before the first commitment; night owls wind down 15 minutes "
               "earlier. Not medical advice.")
    if st.button("Save tonight's plan", type="primary"):
        rec = db.save_recommendation(conn, student_id, demo_date, commitment_at=commitment_at,
                                     preferred_wake=preferred_wake)
        st.success(f"Saved: bedtime {ui.fmt_dt(rec['suggested_bedtime'])}.")
elif has_classes:
    st.caption("Pick a preferred wake time to calculate a bedtime.")

history = ui.rows(conn,
                  "SELECT calculated_at, target_night, commitment_at, wake_at, suggested_bedtime"
                  " FROM Bedtime_Recommendation WHERE student_id = %s ORDER BY recommendation_id DESC",
                  (student_id,))
with st.expander("Saved plans"):
    if history:
        st.dataframe(pd.DataFrame([{
            "Calculated": ui.fmt_dt(r["calculated_at"]),
            "Night of": ui.fmt_day(r["target_night"]),
            "Commitment": ui.fmt_dt(r["commitment_at"]) if r["commitment_at"] else "Free morning",
            "Wake": ui.fmt_dt(r["wake_at"]),
            "Bedtime": ui.fmt_dt(r["suggested_bedtime"]),
        } for r in history]), hide_index=True)
    else:
        st.caption("No saved plans yet.")

# ---------------------------------------------------------------- last seven nights
st.subheader("Last seven nights")
start = demo_date - timedelta(days=6)
(student,) = ui.rows(conn, "SELECT target_min FROM Student WHERE student_id = %s", (student_id,))
nights = {r["log_date"]: r for r in ui.rows(
    conn, "SELECT log_date, sleep_min, shortfall_min FROM v_nightly_sleep"
          " WHERE student_id = %s AND log_date BETWEEN %s AND %s", (student_id, start, demo_date))}
days = [start + timedelta(days=i) for i in range(7)]
if nights:
    chart = pd.DataFrame({
        "Wake date": [f"{d:%Y-%m-%d}" for d in days],
        "Slept (h)": [nights[d]["sleep_min"] / 60 if d in nights else None for d in days],  # None = gap, not zero
        "Target (h)": student["target_min"] / 60,
    })
    st.bar_chart(chart, x="Wake date", y=["Slept (h)", "Target (h)"], stack=False)
    missing = [d for d in days if d not in nights]
    if missing:
        st.caption("Not logged: " + ", ".join(f"{d:%a %m-%d}" for d in missing))

    c1, c2 = st.columns(2)
    c1.metric("Observed shortfall", f"{ui.fmt_min(sum(n['shortfall_min'] for n in nights.values()))} below target")
    c2.metric("Logged nights", f"{len(nights)} of 7")
else:
    st.page_link("pages/3_Daily_log.py", label="No nights logged this week yet. Log last night's sleep in Daily log")

# ---------------------------------------------------------------- latest alert
alert = ui.rows(conn,
                "SELECT a.wake_date, r.name AS rule_name, cr.name, cr.description, cr.url"
                " FROM Alert a JOIN Alert_Rule r ON r.alert_rule_id = a.alert_rule_id"
                " JOIN Campus_Resource cr ON cr.resource_id = r.resource_id"
                " WHERE a.student_id = %s AND a.wake_date <= %s ORDER BY a.wake_date DESC, a.alert_id DESC LIMIT 1",
                (student_id, demo_date))
st.subheader("Latest alert")
if alert:
    a = alert[0]
    st.warning(f"**{a['rule_name']}** (wake date {ui.fmt_day(a['wake_date'])}). Several short nights in a row "
               f"are hard. Support is available: [{a['name']}]({a['url']}). {a['description']}")
else:
    st.caption("No alerts.")

conn.close()
