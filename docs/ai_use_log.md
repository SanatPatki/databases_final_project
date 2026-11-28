# AI-use log

Record only work that actually happened. Add a row each time AI output is used, along with the check a teammate ran on it.

| Date | Tool | What AI produced | Check a teammate performed |
|---|---|---|---|
| (proposal) | Claude | Brainstormed and drafted the proposal | |
| 2026-11-27 | Claude Code (one coordinating session, four subagents) | Schema, views, bedtime function, triggers and demo fixture (`db/`, `db.py`); simulated-data generator; Streamlit pages; Q1–Q6 SQL, Insights page and export script | Automated: 29 unittest tests run against a real MySQL 8.4 database, including the hand-calculated overnight diary (bed 00:40, wake 06:45, 15 + 10 min awake → 340 min). Teammate review: _pending_ |
| 2026-11-28 | Claude Code (one session, Firecrawl connector) | Read the cited sources and wrote `docs/sources.md`. Corrected the reference rows: cola 370 g / 33.3 mg (was 368 g / 33.1 mg), green tea label, new Find@Northeastern URL. Retuned the Q1/Q5 generator constants against Okano et al. 2019 and reseeded `rested`. Renamed `app.py` to `Today.py`. After-midnight last meal now stored on the next date. Q6 default window is now 2026-11-09 | Automated: each FDC value recomputed from the FDC API record (caffeine per 100 g × portion grams). Generator correlations compared with Okano on a scratch database (exam-level r 0.37 vs 0.3–0.4; night-before 0.24 vs < 0.20). All six sanity checks still go the expected direction. Q6 window chosen by scanning all 12 Monday-start weeks. New UI test fails on the old meal code. Full suite: 30 tests OK. Teammate review: _pending_ |
