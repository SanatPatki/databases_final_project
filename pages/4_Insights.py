"""Rested | Insights: the six saved SQL questions (queries/*.sql) on pilot or simulated data."""
from datetime import date

import streamlit as st

import analytics
import db

st.set_page_config(page_title="Rested | Insights")
st.title("Insights")

qids = list(analytics.QUERIES)
qid = st.selectbox("Question", qids, index=qids.index("q3"),
                   format_func=lambda q: f"{q.upper()} · {analytics.QUERIES[q]['title']}")
spec = analytics.QUERIES[qid]
source = st.radio("Data source", ["simulated", "pilot"], horizontal=True)

params = {"data_source": source}
inputs = [(name, default) for name, default in spec["params"].items() if name != "data_source"]
for col, (name, default) in zip(st.columns(max(len(inputs), 1)), inputs):
    label = name.replace("_", " ")
    if isinstance(default, date):
        params[name] = col.date_input(label, default, key=f"{qid}_{name}")
    elif isinstance(default, int):
        params[name] = col.number_input(label, value=default, step=1, key=f"{qid}_{name}")
    else:
        params[name] = col.text_input(label, default, key=f"{qid}_{name}")

conn = db.connect()  # fresh connection per rerun: always reads the latest committed rows
try:
    df = analytics.run(conn, qid, **params)
finally:
    conn.close()

chart = spec["chart"]
st.markdown(f"**{analytics.interpret(qid, df, source)}**")
if qid == "q6":
    st.caption(f"Eligible sample: {df.students_in_window.iloc[0]} students logged sleep in the window; "
               f"{df.students_listed.iloc[0]} listed.")
else:
    counts = [c for c in df.columns if c.startswith("n_")]
    st.caption("Eligible sample: " + " · ".join(
        f"{r[chart['x']]}: " + ", ".join(f"{int(r[c] or 0)} {c[2:].replace('_', ' ')}" for c in counts)
        for r in df.to_dict("records")))

charted = df[df[chart["n"]].fillna(0) > 0]
if charted.empty:
    pass  # the interpretation line above already says there is nothing eligible
elif chart["compare"] and len(charted) < 2:
    missing = ", ".join(df.loc[~df.index.isin(charted.index), chart["x"]].astype(str))
    st.info(f"Comparison skipped: no eligible observations for {missing}.")
else:
    if source == "simulated":
        st.caption("**Patterns built into the generator.**")
    for col, y in zip(st.columns(len(chart["y"])), chart["y"]):
        col.caption(y.replace("_", " "))
        col.bar_chart(charted, x=chart["x"], y=y, horizontal=len(charted) > 4)

st.dataframe(df, hide_index=True)
st.caption(spec["units"])

with st.expander("SQL (runs exactly as shown; the inputs above replace the SET values)"):
    st.code(spec["sql"], language="sql")
