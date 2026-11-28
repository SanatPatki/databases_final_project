"""Rested | Daily log: morning diary, evening diary with study time, and a +1 beverage button."""
from datetime import datetime, time, timedelta

import mysql.connector
import pandas as pd
import streamlit as st

import db
import ui

st.set_page_config(page_title="Rested | Daily log")
st.title("Daily log")

conn = db.connect()
student_id, demo_date = ui.sidebar(conn)

# ---------------------------------------------------------------- morning
st.subheader("Morning: last night's sleep")
st.caption("Logged under the wake date. Submitted diaries can't be edited, and mornings must be entered in date order.")
with st.form("morning", enter_to_submit=False):
    c1, c2 = st.columns(2)
    bed = c1.datetime_input("Went to bed", datetime.combine(demo_date - timedelta(days=1), time(23, 0)), step=300)
    wake = c2.datetime_input("Woke up", datetime.combine(demo_date, time(7, 0)), step=300)
    c1, c2, c3 = st.columns(3)
    latency = c1.number_input("Minutes to fall asleep", 0, 240, 15)
    awakenings = c2.number_input("Times woken up", 0, 30, 0)
    awake = c3.number_input("Minutes awake overnight", 0, 720, 0)
    quality = st.slider("Sleep quality (1 = very poor, 5 = very good)", 1, 5, 3)
    sleepiness = st.slider("Sleepiness now (1 = alert, 5 = very sleepy)", 1, 5, 3)
    if st.form_submit_button("Save morning diary"):
        try:
            checkin_id = db.insert_morning(conn, student_id, wake.date(), bed, wake, latency, awakenings, awake,
                                           quality, sleepiness)
        except mysql.connector.Error as e:
            st.error(ui.explain(e, duplicate=f"A morning diary for {ui.fmt_day(wake.date())} is already saved. "
                                             "Submitted diaries can't be changed."))
        else:
            (n,) = ui.rows(conn, "SELECT log_date, in_bed_min, sleep_min, shortfall_min FROM v_nightly_sleep"
                                 " WHERE checkin_id = %s", (checkin_id,))
            st.success(f"Saved {ui.fmt_day(n['log_date'])}: **{n['sleep_min']} minutes asleep "
                       f"({ui.fmt_min(n['sleep_min'])})**: {n['in_bed_min']} in bed minus {latency + awake} awake. "
                       f"{ui.fmt_min(n['shortfall_min'])} below target.")
            for a in ui.rows(conn, "SELECT cr.name, cr.url FROM Alert a"
                                   " JOIN Alert_Rule r ON r.alert_rule_id = a.alert_rule_id"
                                   " JOIN Campus_Resource cr ON cr.resource_id = r.resource_id"
                                   " WHERE a.student_id = %s AND a.wake_date = %s", (student_id, n["log_date"])):
                st.warning(f"That's several short nights in a row. Support is available: [{a['name']}]({a['url']}).")

recent = ui.rows(conn, "SELECT log_date, bed_time, wake_time, sleep_min, quality FROM v_nightly_sleep"
                       " WHERE student_id = %s AND log_date <= %s ORDER BY log_date DESC LIMIT 7",
                 (student_id, demo_date))
if recent:
    st.dataframe(pd.DataFrame([{
        "Wake date": ui.fmt_day(r["log_date"]), "Bed": ui.fmt_dt(r["bed_time"]), "Wake": ui.fmt_dt(r["wake_time"]),
        "Asleep": ui.fmt_min(r["sleep_min"]), "Quality": r["quality"],
    } for r in recent]), hide_index=True)

# ---------------------------------------------------------------- evening
st.subheader("Evening: how today went")
sections = ui.rows(conn, "SELECT se.section_id, co.code, se.section_code FROM Enrollment e"
                         " JOIN Section se ON se.section_id = e.section_id JOIN Course co ON co.course_id = se.course_id"
                         " WHERE e.student_id = %s ORDER BY co.code", (student_id,))
with st.form("evening", enter_to_submit=False):
    log_date = st.date_input("Evening of", demo_date)
    c1, c2, c3 = st.columns(3)
    stress = c1.slider("Stress (1 = none, 5 = very high)", 1, 5, 3)
    mood = c2.slider("Mood (1 = very low, 5 = very good)", 1, 5, 3)
    worry = c3.slider("Exam worry (1 = none, 5 = very high)", 1, 5, 3)
    c1, c2, c3 = st.columns(3)
    exercise = c1.number_input("Exercise minutes", 0, 1440, 0)
    nap = c2.number_input("Nap minutes", 0, 720, 0)
    meal = c3.time_input("Last meal (optional)", value=None, step=300,
                         help="A time before noon counts as after midnight, on the next date.")
    study = {s["section_id"]: st.number_input(f"Study minutes: {s['code']}-{s['section_code']}", 0, 1440, 0)
             for s in sections}
    if st.form_submit_button("Save evening diary"):
        try:
            db.insert_evening(conn, student_id, log_date, stress, mood, worry, exercise, nap,
                              ui.evening_time(log_date, meal) if meal else None,
                              [(sid, m) for sid, m in study.items() if m > 0])
            st.success(f"Saved the evening of {ui.fmt_day(log_date)}.")
        except mysql.connector.Error as e:
            st.error(ui.explain(e, duplicate=f"An evening diary for {ui.fmt_day(log_date)} is already saved."))

# ---------------------------------------------------------------- caffeine
st.subheader("Caffeine")
beverages = ui.rows(conn, "SELECT beverage_id, name, serving_desc, caffeine_mg_per_serving FROM Beverage ORDER BY name")
with st.form("beverage", enter_to_submit=False):
    c1, c2 = st.columns(2)
    drink = c1.selectbox("Beverage", beverages,
                         format_func=lambda b: f"{b['name']}, {b['serving_desc']} ({b['caffeine_mg_per_serving']} mg)")
    drank_at = c2.datetime_input("Drank at", datetime.combine(demo_date, time(14, 0)), step=300)
    if st.form_submit_button("+1 beverage"):
        try:
            with db.transaction(conn) as cur:
                cur.execute("INSERT INTO Caffeine_Log (student_id, beverage_id, consumed_at, servings)"
                            " VALUES (%s, %s, %s, 1)", (student_id, drink["beverage_id"], drank_at))
            st.success(f"Added one {drink['name']} at {ui.fmt_dt(drank_at)}.")
        except mysql.connector.Error as e:
            st.error(ui.explain(e))

drinks = ui.rows(conn, "SELECT cl.consumed_at, b.name, cl.servings * b.caffeine_mg_per_serving AS mg"
                       " FROM Caffeine_Log cl JOIN Beverage b ON b.beverage_id = cl.beverage_id"
                       " WHERE cl.student_id = %s AND DATE(cl.consumed_at) = %s ORDER BY cl.consumed_at",
                 (student_id, demo_date))
if drinks:
    st.dataframe(pd.DataFrame([{"Time": ui.fmt_time(d["consumed_at"]), "Beverage": d["name"], "Caffeine (mg)": float(d["mg"])}
                               for d in drinks]), hide_index=True)
    st.caption(f"{ui.fmt_day(demo_date)}: {len(drinks)} drinks, {sum(float(d['mg']) for d in drinks):.0f} mg caffeine.")

conn.close()
