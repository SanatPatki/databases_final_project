"""Rested | Sleep diary: last night's sleep (morning), how the day went (evening) with study time, and caffeine,
one tab each. The day's steps link to a tab with ?diary=Evening."""
from datetime import datetime, time, timedelta

import mysql.connector
import streamlit as st

import db
import ui

conn = db.connect()
student_id, demo_date = st.session_state["student_id"], st.session_state["demo_date"]

ui.day_header("Sleep diary", demo_date)
steps = ui.day_steps(conn, student_id, demo_date)  # every diary save reruns the page, so this is up to date
ui.show_steps(steps)
TABS = ["Morning", "Evening", "Caffeine"]
# Open the tab a link asked for, once. st.tabs(bind="query-params") can't do this: it leaves the default tab out of
# the URL, so a link from Evening back to Morning would do nothing.
asked = st.query_params.get("diary")
if asked in TABS:
    st.session_state["diary"] = asked
if asked:
    del st.query_params["diary"]
morning_tab, evening_tab, caffeine_tab = st.tabs(TABS, key="diary", on_change="rerun")

# ---------------------------------------------------------------- morning
with morning_tab:
    st.subheader("Morning: last night's sleep")
    ss = st.session_state
    # A save reruns the page so the form moves on to the next date; the result is shown on that rerun.
    just_saved = ss.pop("morning_saved", None)
    if just_saved:
        (n,) = db.rows(conn, "SELECT log_date, in_bed_min, sleep_min, shortfall_min, latency_min + awake_min AS awake"
                             " FROM v_nightly_sleep WHERE checkin_id = %s", (just_saved,))
        st.success(f"Saved {ui.fmt_day(n['log_date'])}: **{n['sleep_min']} minutes asleep "
                   f"({ui.fmt_min(n['sleep_min'])})**: {n['in_bed_min']} in bed minus {n['awake']} awake. "
                   f"{ui.fmt_min(n['shortfall_min'])} below target.")
        a = ui.latest_alert(conn, student_id, n["log_date"])
        if a and a["wake_date"] == n["log_date"]:
            st.warning(f"That's several short nights in a row. Support is available: [{a['name']}]({a['url']}).",
                       icon=":material/warning:")
        ui.next_link(steps)

    saved = db.rows(conn, "SELECT checkin_id, bed_time, wake_time, sleep_min, quality FROM v_nightly_sleep"
                          " WHERE student_id = %s AND log_date = %s", (student_id, demo_date))
    (latest,) = db.rows(conn, "SELECT MAX(log_date) AS d FROM Checkin WHERE student_id = %s AND kind = 'morning'",
                        (student_id,))
    latest = latest["d"]
    if saved:
        m = saved[0]
        if m["checkin_id"] != just_saved:
            st.info(f"Morning of {ui.fmt_day(demo_date)} is saved: in bed {ui.fmt_dt(m['bed_time'])} to "
                    f"{ui.fmt_dt(m['wake_time'])}, {ui.fmt_min(m['sleep_min'])} asleep, quality {m['quality']} of 5. "
                    "Submitted diaries can't be edited.")
    elif latest and latest > demo_date:
        st.info(f"Mornings go in date order and you've logged up to {ui.fmt_day(latest)}, "
                f"so {ui.fmt_day(demo_date)} can't be added now.")
    else:
        if latest and latest < demo_date - timedelta(days=1):
            # Mornings must arrive in date order (trigger), so once this one is saved the gap can't be filled.
            st.info(f"Your last logged morning is {ui.fmt_day(latest)}. To fill in the mornings since, pick each one "
                    "under **Another day** in the sidebar before saving this one; mornings go in date order.")
        st.caption("Logged under the date you woke up. Saved diaries can't be edited.")
        with st.form("morning", enter_to_submit=False):
            c1, c2 = st.columns(2)
            bed = c1.datetime_input("Went to bed", datetime.combine(demo_date - timedelta(days=1), time(23, 0)), step=300,
                                    format=ui.DATE_FORMAT)
            wake = c2.datetime_input("Woke up", datetime.combine(demo_date, time(7, 0)), step=300,
                                     format=ui.DATE_FORMAT)
            c1, c2, c3 = st.columns(3)
            latency = c1.number_input("Minutes to fall asleep", 0, 240, 15)
            awakenings = c2.number_input("Times woken up", 0, 30, 0)
            awake = c3.number_input("Minutes awake overnight", 0, 720, 0)
            quality = st.slider("Sleep quality (1 = very poor, 5 = very good)", 1, 5, 3)
            sleepiness = st.slider("Sleepiness now (1 = alert, 5 = very sleepy)", 1, 5, 3)
            if st.form_submit_button("Save morning diary", type="primary"):
                try:
                    ss["morning_saved"] = db.insert_morning(conn, student_id, wake.date(), bed, wake, latency, awakenings,
                                                            awake, quality, sleepiness)
                except mysql.connector.Error as e:
                    st.error(ui.explain(e, duplicate=f"A morning diary for {ui.fmt_day(wake.date())} is already saved. "
                                                     "Submitted diaries can't be changed."))
                else:
                    ui.leave(conn)

    recent = db.rows(conn, "SELECT log_date, bed_time, wake_time, sleep_min, quality FROM v_nightly_sleep"
                           " WHERE student_id = %s AND log_date <= %s ORDER BY log_date DESC LIMIT 7",
                     (student_id, demo_date))
    if recent:
        st.dataframe([{
            "Wake date": ui.fmt_day(r["log_date"]), "Bed": ui.fmt_dt(r["bed_time"]), "Wake": ui.fmt_dt(r["wake_time"]),
            "Asleep": ui.fmt_min(r["sleep_min"]), "Quality": r["quality"],
        } for r in recent], hide_index=True)

# ---------------------------------------------------------------- evening
with evening_tab:
    st.subheader("Evening: how today went")
    sections = ui.enrolled(conn, student_id)
    if msg := ss.pop("evening_saved", None):
        st.success(msg)
        ui.next_link(steps)
    evening = db.rows(conn, "SELECT e.stress, e.mood, e.exam_worry, e.exercise_min, e.nap_min, e.last_meal_time,"
                            " (SELECT COALESCE(SUM(minutes), 0) FROM Study_Log s WHERE s.checkin_id = c.checkin_id) AS study"
                            " FROM Checkin c JOIN Evening_Checkin e ON e.checkin_id = c.checkin_id"
                            " WHERE c.student_id = %s AND c.log_date = %s", (student_id, demo_date))
    if evening:
        ev = evening[0]
        st.info(f"Evening of {ui.fmt_day(demo_date)} is saved: stress {ev['stress']}, mood {ev['mood']}, "
                f"exam worry {ev['exam_worry']} (of 5); {ev['exercise_min']} min exercise, {ev['nap_min']} min nap, "
                f"{ev['study']} min study"
                + (f"; last meal {ui.fmt_dt(ev['last_meal_time'])}." if ev["last_meal_time"] else "."))
    else:
        with st.form("evening", enter_to_submit=False):
            log_date = st.date_input("Evening of", demo_date, format=ui.DATE_FORMAT)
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
            if st.form_submit_button("Save evening diary", type="primary"):
                try:
                    db.insert_evening(conn, student_id, log_date, stress, mood, worry, exercise, nap,
                                      ui.evening_time(log_date, meal) if meal else None,
                                      [(sid, m) for sid, m in study.items() if m > 0])
                except mysql.connector.Error as e:
                    st.error(ui.explain(e, duplicate=f"An evening diary for {ui.fmt_day(log_date)} is already saved."))
                else:
                    ss["evening_saved"] = f"Saved the evening of {ui.fmt_day(log_date)}."
                    ui.leave(conn)

# ---------------------------------------------------------------- caffeine
with caffeine_tab:
    st.subheader("Caffeine")
    beverages = db.rows(conn, "SELECT beverage_id, name, serving_desc, caffeine_mg_per_serving FROM Beverage ORDER BY name")
    with st.form("beverage", enter_to_submit=False):
        c1, c2 = st.columns(2)
        drink = c1.selectbox("Beverage", beverages,
                             format_func=lambda b: f"{b['name']}, {b['serving_desc']} ({b['caffeine_mg_per_serving']} mg)")
        drank_at = c2.datetime_input("Drank at", datetime.combine(demo_date, time(14, 0)), step=300, format=ui.DATE_FORMAT)
        if st.form_submit_button("+1 beverage", type="primary"):
            try:
                with db.transaction(conn) as cur:
                    cur.execute("INSERT INTO Caffeine_Log (student_id, beverage_id, consumed_at, servings)"
                                " VALUES (%s, %s, %s, 1)", (student_id, drink["beverage_id"], drank_at))
                st.success(f"Added one {drink['name']} at {ui.fmt_dt(drank_at)}.")
            except mysql.connector.Error as e:
                st.error(ui.explain(e))

    drinks = db.rows(conn, "SELECT cl.consumed_at, b.name, cl.servings * b.caffeine_mg_per_serving AS mg"
                           " FROM Caffeine_Log cl JOIN Beverage b ON b.beverage_id = cl.beverage_id"
                           " WHERE cl.student_id = %s AND DATE(cl.consumed_at) = %s ORDER BY cl.consumed_at",
                     (student_id, demo_date))
    if drinks:
        st.dataframe([{"Time": ui.fmt_time(d["consumed_at"]), "Beverage": d["name"], "Caffeine (mg)": float(d["mg"])}
                      for d in drinks], hide_index=True)
        st.caption(f"{ui.fmt_day(demo_date)}: {len(drinks)} drink{'s' * (len(drinks) != 1)}, {sum(float(d['mg']) for d in drinks):.0f} mg caffeine.")

conn.close()
