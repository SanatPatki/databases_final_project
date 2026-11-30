"""Rested | Insights: the six saved SQL questions (queries/*.sql) on pilot or simulated data."""
import re
from datetime import date

import altair as alt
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


def bars(rows, y):
    """One horizontal bar per result row, in the order the SQL returns them, each labelled with its value. In a
    comparison the first row is the group the question is about, so it gets the accent colour."""
    rows = rows.dropna(subset=[y])
    order = list(rows[chart["x"]])
    color = alt.condition(alt.datum[chart["x"]] == order[0], alt.value(ui.BLUE), alt.value(ui.GREY)) \
        if chart["compare"] else alt.value(ui.BLUE)
    low, high = min(rows[y].min(), 0), max(rows[y].max(), 0)
    pad = (high - low or 1) * 0.15  # room for the labels
    scale = alt.Scale(domain=[low - pad if low < 0 else 0, high + pad if high > 0 else 0], nice=False)
    base = alt.Chart(rows).encode(
        y=alt.Y(f"{chart['x']}:N", scale=alt.Scale(domain=order), sort=None, title=None,
                axis=alt.Axis(labelLimit=260, ticks=False, domain=False)),
        x=alt.X(f"{y}:Q", axis=None, scale=scale), tooltip=[chart["x"], y])
    text = dict(color=ui.INK, fontSize=16, fontWeight=600)
    return (base.mark_bar(size=24, cornerRadiusEnd=4).encode(color=color)
            + base.transform_filter(alt.datum[y] >= 0).mark_text(align="left", dx=8, **text).encode(text=f"{y}:Q")
            + base.transform_filter(alt.datum[y] < 0).mark_text(align="right", dx=-8, **text).encode(text=f"{y}:Q")
            ).properties(height=alt.Step(48), background="transparent")


with st.container(border=True, key="card_result"):
    st.caption(question)
    with st.container(key="finding"):
        st.markdown(f"**{analytics.interpret(qid, df, source)}**")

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
                st.caption(y.replace("_", " "))
                st.altair_chart(bars(charted, y), alt=f"{y.replace('_', ' ')} by {chart['x'].replace('_', ' ')}")

    if qid == "q6":
        st.caption(f"Eligible sample: {df.students_in_window.iloc[0]} students logged sleep in the window; "
                   f"{df.students_listed.iloc[0]} listed.")
    else:
        counts = [c for c in df.columns if c.startswith("n_")]
        st.caption("Eligible sample: " + " · ".join(
            f"{r[chart['x']]}: " + ", ".join(f"{int(r[c] or 0)} {c[2:].replace('_', ' ')}" for c in counts)
            for r in df.to_dict("records")))

st.caption(spec["units"])
st.dataframe(df, hide_index=True)

with st.expander("SQL (runs exactly as shown; the inputs above replace the SET values)"):
    st.code(spec["sql"], language="sql")
