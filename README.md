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

## Using Rested

There are no passwords: a profile is a pseudonym plus a few facts. The sidebar keeps the chosen student (also in the URL, so a refresh stays put) and a **View another day** picker that defaults to today.

1. **Get started:** a first visit lands here. Create a profile: pseudonym, date of birth, chronotype and a sleep target in hours. The target must fit the CDC guideline for your age. Or continue as an existing profile.
2. **Schedule and profile → Add a class:** course code, title, section, days, start and end time, semester and first/last class date (default Fall 2026, 2026-09-09 to 2026-12-09). Sections are shared. If the section is already in Rested you join it with its meetings and assessments, and the page says the days and times you typed were not used.
3. **Schedule and profile → Add an assessment:** an exam, quiz, project or presentation in one of your sections. The tables above the forms list meetings and assessments, upcoming first.
4. **Today:** tonight's plan works back from tomorrow's first class or assessment. Wake 60 minutes before it, then count back your sleep target. *Save tonight's plan* keeps it under **Saved plans**. With no class tomorrow it is a free morning and asks for a wake time.
5. **Daily log → Morning:** log last night's sleep under the wake date. Mornings go in date order and can't be edited. The form starts on the day after your latest logged morning, so a new student can catch up on the last few nights one after another.
6. **Alert:** three short nights in a row (under 6 hours) bring up a supportive link to Find@Northeastern on Daily log and Today.
7. **Insights:** cohort queries over the simulated semester, or over pilot data once real profiles have logged enough.

**Demo Student** has a Wed 10:00 AM class (DEMO 1000) and morning diaries on 2026-10-18 and 2026-10-19. Pick Tue 2026-10-20 in *View another day* to see its week:

- Today shows wake 9:00 AM and bedtime 1:00 AM.
- Logging the 2026-10-20 morning (bed 00:40, wake 06:45, 15 min to fall asleep, 10 min awake) gives 340 minutes and the three-short-nights alert.

To reset `rested_demo` after a rehearsal, run `.venv/bin/python scripts/reset_demo.py`. It takes about 10 seconds.

## Layout

| Path | Contents |
|---|---|
| `Today.py`, `pages/` | Streamlit pages: Today, Get started, Schedule and profile, Daily log, Insights |
| `db.py` | Connection, the transactional write paths (profiles, classes, diaries, bedtimes), and the SQL file applier |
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
