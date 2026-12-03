# AI-use log

Record only work that actually happened. Add an entry each time AI output is used, along with the check a teammate ran on it.

Tools: Claude (proposal), Claude Code (code, docs, browser checks), Claude Design (UI mockups).

| Date | What AI did | How it was checked |
|---|---|---|
| Proposal | Brainstormed and drafted the proposal | |
| 11-27 | First version of the schema, triggers, bedtime function, data generator, Streamlit pages and Q1–Q6 SQL | 29 tests on a real MySQL 8.4 database, including a hand-calculated overnight diary |
| 11-28 | Read the cited sources into `docs/sources.md`, corrected three reference rows, retuned the generator to Okano et al. 2019 | Values recomputed from the FDC API; generator correlations compared with Okano; 30 tests pass |
| 11-28 | UX wording pass, EER diagram, demo video | EER checked against the 18 foreign keys; 31 tests pass |
| 11-28 | Profile sign-up, add class/assessment forms, catch-up logging | 47 tests pass; full flow run in a browser |
| 11-29 | UI redesign: dark theme, charts, tabs | Tests pass; checked at desktop and phone width (found and fixed two bugs) |
| 11-30 | One-question-at-a-time sign-up, HTML/CSS charts, Insights table | Tests pass; browser check found a dropped stylesheet, now tested |
| 12-03 | Merged PR #9, then restored the original generator and kept the study citations | Rebuilt data matches `rested` exactly; every flow run in a browser |

Teammate review of each entry: _pending_
