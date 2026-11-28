# AI-use log

Record only work that actually happened. Add a row each time AI output is used, along with the check a teammate ran on it.

| Date | Tool | What AI produced | Check a teammate performed |
|---|---|---|---|
| (proposal) | Claude | Brainstormed and drafted the proposal | |
| 2026-11-27 | Claude Code (one coordinating session, four subagents) | Schema, views, bedtime function, triggers and demo fixture (`db/`, `db.py`); simulated-data generator; Streamlit pages; Q1–Q6 SQL, Insights page and export script | Automated: 29 unittest tests run against a real MySQL 8.4 database, including the hand-calculated overnight diary (bed 00:40, wake 06:45, 15 + 10 min awake → 340 min). Teammate review: _pending_ |
