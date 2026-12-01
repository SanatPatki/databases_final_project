"""Usage: python scripts/export_queries.py <dbname>
Runs Q1-Q6 with their default parameters (the SET values in queries/*.sql) through analytics.run, the same path the
Insights page uses, and writes docs/query_outputs.md: the source for group29_queries_and_output.pdf."""
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import analytics  # noqa: E402
import db  # noqa: E402

OUT = ROOT / "docs" / "query_outputs.md"


def cell(value):
    if value is None or value != value:  # None or NaN
        return ""
    if isinstance(value, float):
        value = f"{value:g}"
    return str(value).replace("|", "\\|")


def md_table(df):
    lines = ["| " + " | ".join(df.columns) + " |", "|" + "---|" * len(df.columns)]
    lines += ["| " + " | ".join(cell(v) for v in row) + " |" for row in df.itertuples(index=False)]
    return "\n".join(lines)


def main(dbname):
    conn = db.connect(dbname)
    parts = [f"# Group 29 · Rested · Q1-Q6 queries and output\n\n"
             f"Database `{dbname}`, generated {datetime.now():%Y-%m-%d %H:%M} by `scripts/export_queries.py` "
             f"with each file's default parameters. The Insights page runs the identical SELECT.\n"]
    try:
        for qid, spec in analytics.QUERIES.items():
            df = analytics.run(conn, qid)
            params = ", ".join(f"@{k} = {v}" for k, v in spec["params"].items())
            parts.append(f"\n## {qid.upper()} · {spec['title']}\n\n"
                         f"```sql\n{spec['sql'].strip()}\n```\n\n"
                         f"**Parameters used:** {params} (data source: {spec['params']['data_source']})  \n"
                         f"**Units and row labels:** {spec['units']}\n\n"
                         f"**Output** ({len(df)} rows):\n\n{md_table(df)}\n\n"
                         f"*{analytics.interpret(qid, df, spec['params']['data_source'])}*\n\n"
                         f"**Published finding:** {spec['research']}\n")
    finally:
        conn.close()
    OUT.write_text("".join(parts))
    print(f"wrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
