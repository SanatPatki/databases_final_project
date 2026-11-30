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
.venv/bin/streamlit run app.py
```

`DB_NAME` in `.env` picks the database (default `rested_demo`). To record pilot check-ins, set it to `rested`.

## Using Rested

There are no passwords: a profile is a pseudonym plus a few facts. The signed-in profile is kept in the URL, so a refresh stays put. The sidebar lists the pages you use most first (**Every day**, then **Explore**, then **Set up**) and has an **Another day** picker that defaults to today. Tonight's plan and Sleep diary show the day you are viewing.

Setting up takes two steps: your profile, then your classes. Your classes shows how far along you are. After that, Tonight's plan and Sleep diary show the same three steps for the day, and each save links to the next one:

| Step | Status |
|---|---|
| 1. Log last night | *Missed* once a later morning is logged, because mornings go in date order |
| 2. Save tonight's plan | *Plan changed* when the saved plan no longer matches the calculation, such as after adding an earlier exam. *Needs a class* until you have one |
| 3. Log your evening | |

Otherwise a step is *Next*, *To do* or *Done*. The steps are a guide and can be done in any order. They are worked out from saved rows each time; nothing extra is stored.

1. **Get started:** a first visit shows only this page, with no menu. Create a profile by answering one question at a time (Enter or *Next* to go on, *Back* keeps your answers): pseudonym, date of birth, chronotype and a sleep target in hours. The target must fit the CDC guideline for your age. Or continue as an existing profile.
2. **Your classes → Add a class:** creating a profile brings you here. Enter course code, title, section, days, start and end time, semester and first/last class date (default Fall 2026, 2026-09-09 to 2026-12-09). Sections are shared. If the section is already in Rested you join it with its meetings and assessments, and the page says the days and times you typed were not used.
3. **Your classes → Add an exam:** an exam in one of your sections. The tables above the forms list meetings and exams, upcoming first. (The schema also stores quizzes, projects and presentations; the simulated cohort uses them.)
4. **Tonight's plan:** once you have a class, the app opens here. The plan works back from tomorrow's first class or exam: wake 60 minutes before it, then count back your sleep target (and 15 minutes to wind down for night owls). The bar under the bedtime shows those parts. The **Last night** ring is minutes asleep as a share of your target, for the day you are viewing. *Save tonight's plan* keeps it under **Saved plans**. With no class tomorrow it is a free morning and asks for a wake time.
5. **Sleep diary:** one tab each for Morning, Evening and Caffeine. Under **Morning**, log last night's sleep under the date you woke up. Mornings go in date order and can't be edited. If you missed some, the page says so: pick each missed day under **Another day** and log it before today's.
6. **Alert:** three short nights in a row (under 6 hours) bring up a supportive link to Find@Northeastern on Sleep diary and Tonight's plan.
7. **Insights:** cohort queries over the simulated semester, or over pilot data once real profiles have logged enough.
8. **Your profile:** edit your details, or *Switch profile* to go back to Get started.

**Demo Student** has a Wed 10:00 AM class (DEMO 1000) and morning diaries on 2026-10-18 and 2026-10-19. Continue as Demo Student and pick Tue 2026-10-20 under *Another day* to see its week:

- Tonight's plan shows wake 9:00 AM and bedtime 1:00 AM.
- Logging the 2026-10-20 morning (bed 00:40, wake 06:45, 15 min to fall asleep, 10 min awake) gives 340 minutes and the three-short-nights alert.

To reset `rested_demo` after a rehearsal, run `.venv/bin/python scripts/reset_demo.py`. It takes about 10 seconds.

## Layout

| Path | Contents |
|---|---|
| `app.py`, `views/` | Streamlit entry point (navigation, signed-in student, day picker) and its pages: profile, classes, today, sleep_diary, insights |
| `ui.py` | Shared page code: the signed-in student, the day's steps, the animated ring, bars and weekly chart, the query result table, formatting |
| `.streamlit/config.toml`, `style.css`, `static/fonts/` | Theme, the CSS the theme can't express, and the bundled Barlow fonts (SIL Open Font License, `OFL.txt`), so the app looks the same offline. Restart Streamlit after changing the theme. |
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
