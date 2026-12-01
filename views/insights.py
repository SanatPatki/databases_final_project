"""Rested | Insights: the six saved SQL questions (queries/*.sql) on pilot or simulated data."""
import re
from datetime import date

import streamlit as st

import analytics
import db
import ui

st.title("Insights")

# Labels for the SQL parameters; the help text comes from each SET line's comment in the query file.
LABELS = {
    "week_start": "Week starting (Monday)", "window_start": "Window starts", "min_nights": "Nights needed",
    "early_before": "Early class before", "late_after": "Late caffeine after", "short_min": "Short sleep under (min)",
    "rating_min": "High rating from", "min_dates": "Matched dates needed", "heavy_min": "Heavy week from (assessments)",
}

# Readable headings for the result columns; the table shows each SQL name underneath.
HEADINGS = {
    "measure": "Sleep measure", "n_students": "Students", "n_exams": "Exams", "mean_sleep_h": "Mean sleep (h)",
    "n_short": "Short-sleep exams", "dev_short_pp": "Score vs own average after short sleep (points)",
    "dev_other_pp": "Score vs own average after other sleep (points)", "slope_pp_per_hour": "Points per extra hour of sleep",
    "student_group": "Student group", "n_below_target": "Below target", "pct_below": "Below target (%)",
    "mean_sleep_min": "Mean sleep (min)", "students_below_target": "Who was below target",
    "caffeine_night": "Type of night", "n_nights": "Nights", "mean_latency_min": "Time to fall asleep (min)",
    "paired_diff_min": "Late minus earlier (min)", "week_type": "Week type", "n_student_weeks": "Student-weeks",
    "mean_assessments": "Assessments per week", "mean_stress": "Stress (1-5)", "mean_exam_worry": "Exam worry (1-5)",
    "spread_quartile": "Bedtime spread quartile", "sd_range_min": "Bedtime SD range (min)",
    "mean_bedtime_sd_min": "Mean bedtime SD (min)", "mean_quality": "Sleep quality (1-5)", "student": "Student",
    "chronotype": "Chronotype", "matched_dates": "Matched dates", "short_nights": "Short nights",
    "short_nights_evening_missing": "Short nights, no evening diary", "students_in_window": "Students in window",
    "students_listed": "Students listed",
}

qids = list(analytics.QUERIES)
qid = st.selectbox("Question", qids, index=qids.index("q3"),
                   format_func=lambda q: f"{q.upper()} · {analytics.QUERIES[q]['title']}")
spec = analytics.QUERIES[qid]
source = st.radio("Data source", ["simulated", "pilot"], horizontal=True)

params = {"data_source": source}
inputs = [(name, default) for name, default in spec["params"].items() if name != "data_source"]
for col, (name, default) in zip(st.columns(max(len(inputs), 1)), inputs):
    label, helptext = LABELS.get(name, name.replace("_", " ")), spec["param_help"].get(name)
    if isinstance(default, date):
        params[name] = col.date_input(label, default, key=f"{qid}_{name}", help=helptext, format=ui.DATE_FORMAT)
    elif isinstance(default, int):
        params[name] = col.number_input(label, value=default, step=1, key=f"{qid}_{name}", help=helptext)
    else:
        params[name] = col.text_input(label, default, key=f"{qid}_{name}", help=helptext)
question = re.sub(r"@(\w+)", lambda m: str(params.get(m[1], m[0])), spec["question"])

conn = db.connect()  # fresh connection per rerun: always reads the latest committed rows
try:
    df = analytics.run(conn, qid, **params)
finally:
    conn.close()

chart = spec["chart"]

with st.container(border=True, key="card_result"):
    st.caption(question)
    with st.container(key="finding"):
        st.markdown(f"**{analytics.interpret(qid, df, source)}**")
    st.caption(f"**Published finding.** {spec['research']} The simulated semester is tuned to these numbers "
               f"(docs/sources.md).")

    charted = df[df[chart["n"]].fillna(0) > 0]
    if charted.empty:
        pass  # the finding above already says there is nothing eligible
    elif chart["compare"] and len(charted) < 2:
        missing = ", ".join(df.loc[~df.index.isin(charted.index), chart["x"]].astype(str))
        st.info(f"Comparison skipped: no eligible observations for {missing}.")
    else:
        if source == "simulated":
            st.markdown("**Patterns built into the generator.**")
        for y in chart["y"]:
            if charted[y].notna().any():
                st.markdown(f"**{HEADINGS[y]}**")
                # In a comparison the first row is the group the question is about, so it gets the accent colour.
                first = charted.index[0]
                ui.bar_chart([(r[chart["x"]], r[y], i == first or not chart["compare"])
                              for i, r in charted.dropna(subset=[y]).iterrows()],
                             f"{HEADINGS[y]} by {HEADINGS[chart['x']]}")

    if qid == "q6":
        st.caption(f"Eligible sample: {df.students_in_window.iloc[0]} students logged sleep in the window; "
                   f"{df.students_listed.iloc[0]} listed.")
    else:
        counts = [c for c in df.columns if c.startswith("n_")]
        st.caption("Eligible sample: " + " · ".join(
            f"{r[chart['x']]}: " + ", ".join(f"{int(r[c] or 0)} {c[2:].replace('_', ' ')}" for c in counts)
            for r in df.to_dict("records")))

with st.container(border=True, key="card_table"):
    with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
        st.subheader("Query result", anchor=False, width="content")
        st.caption(f"{len(df)} row{'s' * (len(df) != 1)} · {len(df.columns)} columns", width="content")
    ui.result_table(df, HEADINGS)
    st.caption(spec["units"])
    with st.expander("SQL (runs exactly as shown; the inputs above replace the SET values)", icon=":material/database:"):
        st.code(spec["sql"], language="sql", line_numbers=True, wrap_lines=True, height=480)
