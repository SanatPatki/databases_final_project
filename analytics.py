"""The six saved analytical questions (queries/q*.sql), shared by pages/4_Insights.py and scripts/export_queries.py.

Each SQL file is the single source of truth: a comment block, `SET @param = default;` lines, then one SELECT.
run() re-issues every SET with the caller's value (or the file's default) as a query parameter, then runs the
file's SELECT unchanged, so Workbench, the app and the export all execute the identical query.
"""
import re
from datetime import date
from decimal import Decimal
from pathlib import Path

import pandas as pd

import db

QUERY_DIR = Path(__file__).resolve().parent / "queries"

# chart: x = row label column, y = value columns (one small chart each), n = column that must be > 0 for a row
# to be charted, compare = rows are cohorts, so skip the chart unless at least two have observations.
QUERIES = {
    "q1": dict(title="Pre-exam sleep and exam scores", file="q1_pre_exam_sleep.sql",
               chart=dict(x="measure", y=["slope_pp_per_hour", "dev_short_pp"], n="n_exams", compare=True),
               units="Rows: sleep measure over the same eligible exams. Sleep in hours; score deviation in percentage "
                     "points from the student's own mean exam %; slope in points per extra hour of sleep."),
    "q2": dict(title="Who fell below target?", file="q2_below_target.sql",
               chart=dict(x="student_group", y=["pct_below"], n="n_students", compare=True),
               units="Rows: student group. n_students = eligible students (denominator); pct_below in %; "
                     "mean_sleep_min in minutes per logged night."),
    "q3": dict(title="Caffeine timing and sleep latency", file="q3_caffeine_latency.sql",
               chart=dict(x="caffeine_night", y=["mean_latency_min"], n="n_nights", compare=True),
               units="Rows: night category for students with both late and earlier-only nights. Latency in minutes "
                     "to fall asleep (mean of per-student means); paired_diff_min = mean within-student late - earlier."),
    "q4": dict(title="Assessment load", file="q4_assessment_load.sql",
               chart=dict(x="week_type", y=["mean_sleep_min", "mean_stress", "mean_exam_worry"], n="n_student_weeks",
                          compare=True),
               units="Rows: student-week type. Sleep in minutes per logged night; stress and exam worry on 1-5 scales; "
                     "mean_assessments = distinct assessments per student-week."),
    "q5": dict(title="Bedtime regularity and sleep quality", file="q5_bedtime_regularity.sql",
               chart=dict(x="spread_quartile", y=["mean_quality"], n="n_student_weeks", compare=True),
               units="Rows: quartile of weekly bedtime spread (standard deviation, minutes), most regular first. "
                     "Quality on a 1-5 scale."),
    "q6": dict(title="Repeated short sleep and stress", file="q6_short_sleep_stress.sql",
               chart=dict(x="student", y=["matched_dates"], n="matched_dates", compare=False),
               units="Rows: listed students. Counts are wake dates in the 7-day window; short = under 6 h of sleep; "
                     "a blank student row means nobody qualified."),
}

_SET = re.compile(r"SET\s+@(\w+)\s*=\s*(.+)", re.IGNORECASE | re.DOTALL)


def _literal(text):
    text = text.strip()
    if text[0] in "'\"":
        value = text[1:-1]
        return date.fromisoformat(value) if re.fullmatch(r"\d{4}-\d\d-\d\d", value) else value
    return float(text) if "." in text else int(text)


def _comment(sql, label):
    """Text of the `-- <label>:` comment block, continuation lines joined; "" if absent."""
    match = re.search(rf"^-- {label}: (.*(?:\n--   .*)*)", sql, re.MULTILINE)
    return re.sub(r"\n--\s+", " ", match[1]) if match else ""


def _load(spec):
    spec["sql"] = (QUERY_DIR / spec["file"]).read_text()
    spec["params"], selects = {}, []
    for stmt in db.statements(spec["sql"]):
        match = _SET.fullmatch(stmt.strip())
        if match:
            spec["params"][match[1]] = _literal(match[2])
        else:
            selects.append(stmt)
    if len(selects) != 1 or "data_source" not in spec["params"]:
        raise ValueError(f"{spec['file']}: expected SET @data_source and exactly one SELECT")
    spec["select"] = selects[0]
    # Shown on the Insights page: the "-- Question:" and "-- Research:" comments and each SET line's trailing comment.
    spec["question"], spec["research"] = _comment(spec["sql"], "Question"), _comment(spec["sql"], "Research")
    spec["param_help"] = dict(re.findall(r"^SET\s+@(\w+)\s*=.*?;\s*--\s*(.+)$", spec["sql"], re.MULTILINE))


for _spec in QUERIES.values():
    _load(_spec)


def run(conn, qid, **params):
    """Run query `qid` with the file's defaults overridden by `params`; returns the result as a DataFrame."""
    spec = QUERIES[qid]
    unknown = set(params) - set(spec["params"])
    if unknown:
        raise ValueError(f"{qid} has no parameter(s) {sorted(unknown)}")
    cur = conn.cursor()
    try:
        for name, default in spec["params"].items():  # name comes from the trusted SQL file
            cur.execute(f"SET @{name} = %s", (params.get(name, default),))
        cur.execute(spec["select"])
        df = pd.DataFrame(cur.fetchall(), columns=cur.column_names)
    finally:
        cur.close()
    for col in df.columns:  # DECIMAL -> float so charts and formatting work
        if any(isinstance(v, Decimal) for v in df[col]):
            df[col] = df[col].astype(float)
    return df


def _fmt_min(minutes):
    return f"{int(minutes // 60)}h {int(round(minutes % 60)):02d}m"


def interpret(qid, df, data_source=None):
    """One plain-language sentence describing the result of run(conn, qid)."""
    empty = f"No eligible observations for {data_source} data yet." if data_source else "No eligible observations yet."
    n_col = QUERIES[qid]["chart"]["n"]
    rows = {r[QUERIES[qid]["chart"]["x"]]: r for r in df.to_dict("records") if (r.get(n_col) or 0) > 0}
    if qid == "q6":
        if df.empty or not df["students_in_window"].iloc[0]:
            return empty
        r = df.iloc[0]
        return (f"{r.students_listed} of {r.students_in_window} students who logged sleep in this window had "
                f"repeated short nights followed by a high-stress or high-worry evening; short nights without an "
                f"evening diary count as unknown, not as matches.")
    if not rows:
        return empty
    first, last = df.iloc[0], df.iloc[-1]
    if len(rows) < 2:
        label, r = next(iter(rows.items()))
        return f"Only '{label}' has eligible observations ({int(r[n_col])}), so there is no comparison yet."
    if qid == "q1":
        return (f"On {int(first.n_exams)} exams from {int(first.n_students)} students, each extra hour of 7-night mean "
                f"sleep went with {first.slope_pp_per_hour:+.1f} points versus the student's own average, compared "
                f"with {last.slope_pp_per_hour:+.1f} points per hour of exam-morning sleep.")
    if qid == "q2":
        return (f"{first.pct_below:.0f}% of {int(first.n_students)} night owls with a pre-9 AM class averaged below "
                f"their sleep target that week, versus {last.pct_below:.0f}% of {int(last.n_students)} other students.")
    if qid == "q3":
        late, early = df.iloc[0], df.iloc[1]
        diff = late.paired_diff_min
        return (f"Across {int(late.n_students)} students with both kinds of nights, late-caffeine nights took "
                f"{abs(diff):.1f} minutes {'longer' if diff >= 0 else 'less'} to fall asleep on average "
                f"({late.mean_latency_min:.1f} vs {early.mean_latency_min:.1f} min).")
    if qid == "q4":
        return (f"Heavy weeks ({int(first.n_student_weeks)} student-weeks) averaged {_fmt_min(first.mean_sleep_min)} "
                f"of sleep with stress {first.mean_stress:.1f}/5 and worry {first.mean_exam_worry:.1f}/5, versus "
                f"{_fmt_min(last.mean_sleep_min)}, {last.mean_stress:.1f}/5 and {last.mean_exam_worry:.1f}/5 in "
                f"{int(last.n_student_weeks)} lighter weeks.")
    if qid == "q5":
        lo, hi = list(rows.values())[0], list(rows.values())[-1]
        return (f"The most regular student-weeks (bedtime SD about {lo['mean_bedtime_sd_min']:.0f} min) averaged "
                f"sleep quality {lo['mean_quality']:.2f}/5, versus {hi['mean_quality']:.2f}/5 for the least regular "
                f"(about {hi['mean_bedtime_sd_min']:.0f} min).")
    raise KeyError(qid)
