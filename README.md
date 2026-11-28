# Rested

CS3200 Group 29 prototype: a Streamlit app backed by MySQL 8 that plans a student's bedtime around tomorrow's first class or exam and tracks sleep against their target. The spec is `docs/prototype_plan.md`.

## Databases

| Name | Contents | Reset by `reset_demo.py`? |
|---|---|---|
| `rested_demo` | Simulated semester plus the demo student. Used for the live walkthrough. | Yes, and it is the only database the script will touch. |
| `rested` | Simulated semester plus any pilot check-ins the team records. | Never. |

## Setup (once)

1. Start MySQL 8.
2. Copy `.env.example` to `.env` and fill in host, port, user and password.
3. Install dependencies and build both databases:

```sh
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python scripts/build_db.py rested          # schema, views, function, triggers, reference rows
.venv/bin/python scripts/seed_simulated.py rested    # 100 simulated students (fixed seed)
.venv/bin/python scripts/reset_demo.py               # builds rested_demo: simulated data + demo student
```

## Run

```sh
.venv/bin/streamlit run Today.py
```

`DB_NAME` in `.env` picks the database (default `rested_demo`). To record pilot check-ins, set it to `rested`.

## Demo walkthrough

The defaults are student "Demo Student" and demo date Tue 2026-10-20.

1. **Today:** the next commitment is the Wed 10:00 AM class. Wake 9:00 AM, bedtime 1:00 AM Wed.
2. **Daily log → Morning:**
   - Enter bed 2026-10-20 00:40, wake 06:45, 15 min to fall asleep, 10 min awake.
   - The saved summary shows **340 min (5h 40m)** and one new alert that links to Find@Northeastern.
   - Clicking save again shows "already saved" and changes nothing.
3. **Today:** shows **6h 45m below target** and **3 of 7** nights logged. Refresh; the diary and alert are still there.
4. **Schedule and profile:** add an exam in DEMO 1000 on 2026-10-21 at 08:00.
5. **Today:**
   - Wake 7:00 AM, bedtime **11:00 PM Tue**.
   - Click *Calculate & save bedtime*. The history keeps both calculations if you also saved before adding the exam.
6. **Insights:** opens on Q3. Switch between simulated and pilot data. Pilot shows "no eligible observations" until the team logs data.

To reset after a rehearsal, run `.venv/bin/python scripts/reset_demo.py`. It takes about 10 seconds.

## Layout

| Path | Contents |
|---|---|
| `Today.py`, `pages/` | Streamlit pages: Today, Schedule and profile, Daily log, Insights |
| `db.py` | Connection, the transactional write path, and the SQL file applier |
| `db/` | Numbered SQL: tables, views, bedtime function, triggers, reference rows. Each file opens in Workbench as-is. |
| `queries/` | Q1–Q6. Each file holds the question, its `SET @param` defaults and one SELECT. |
| `analytics.py` | Runs the query files for the Insights page and the export |
| `scripts/` | `build_db.py`, `seed_simulated.py`, `demo_fixture.py`, `reset_demo.py`, `export_queries.py` |
| `docs/` | Plan, EER diagram, sources, simulation report, query outputs, AI-use log |

## Query outputs for the PDF

```sh
.venv/bin/python scripts/export_queries.py rested    # writes docs/query_outputs.md
```

This runs the same SELECTs the Insights page runs.

## Tests

```sh
.venv/bin/python -m unittest discover tests
```

The tests build and drop their own `rested_test*` databases and never touch `rested` or `rested_demo`.
