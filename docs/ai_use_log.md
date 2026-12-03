# AI-use log

Record only work that actually happened. Add an entry each time AI output is used, along with the check a teammate ran on it.

We wrote the schema, triggers, Q1–Q6 queries and app logic ourselves. We used AI (Claude, Claude Code, Claude Design) mainly for boilerplate, for diagnosing errors while we worked, and for checking our work in a browser.

| Date | What AI helped with | How it was checked |
|---|---|---|
| Proposal | Brainstorming and tightening the proposal draft | |
| 11-27 | Boilerplate for the Streamlit pages and test setup; debugging trigger and query errors | 29 tests on a real MySQL 8.4 database |
| 11-28 | Summarising the cited sources into `docs/sources.md`; spotting three reference rows that didn't match | Values recomputed from the FDC API; 30 tests pass |
| 11-28 | Rendering the EER diagram; wording suggestions on forms | EER checked against the 18 foreign keys |
| 11-28 | Form boilerplate for sign-up and add class/assessment; debugging the catch-up logging | 47 tests pass; full flow run in a browser |
| 11-29 | UI mockups and CSS for the dark theme | Checked at desktop and phone width |
| 11-30 | HTML/CSS chart markup; diagnosing a stylesheet Streamlit was dropping | Tests pass |
| 12-03 | Help rebasing PR #9 and restoring the original generator | Rebuilt data matches `rested` exactly |
