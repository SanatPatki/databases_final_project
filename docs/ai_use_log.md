# AI-use log

Record only work that actually happened. Add an entry each time AI output is used, along with the check a teammate ran on it.

We wrote the schema, triggers, Q1–Q6 queries and app logic ourselves. We used AI (Claude, Claude Code, Claude Design) mainly for boilerplate, for diagnosing errors while we worked, and for checking our work in a browser.

| Date | What AI helped with | How it was checked |
|---|---|---|
| Proposal | Brainstorming project ideas with us and tightening the wording of the proposal draft | |
| 11-27 | Boilerplate for the Streamlit pages, the demo fixture and the unittest setup that builds a fresh test database. Helped diagnose errors in our triggers and queries as we wrote them | 29 tests run against a real MySQL 8.4 database, including an overnight diary we calculated by hand (bed 00:40, wake 06:45, 15 + 10 min awake → 340 min) |
| 11-28 | Summarising the studies and USDA FoodData Central records we cited into `docs/sources.md`, and spotting reference rows whose numbers didn't match their source (cola portion and caffeine, the green tea label, an outdated Find@Northeastern URL). Helped debug a last meal after midnight being stored on the wrong date | Each caffeine value recomputed from the FDC API (caffeine per 100 g × portion grams); a new test fails on the old meal code; 30 tests pass |
| 11-28 | Rendering our EER diagram to `docs/eer.png` and `docs/eer.svg`, and suggesting clearer labels and help text for the form inputs | Every relationship in the diagram checked against the 18 foreign keys in the live database; 31 tests pass |
| 11-28 | Form boilerplate for the Get started, Add a class and Add an assessment pages, and help debugging the catch-up logging for missed mornings | 47 tests pass, including ones that confirm a failed write rolls back and that three catch-up mornings raise one alert; the next-loggable-date logic was broken on purpose to confirm its tests fail; full flow run in a browser |
| 11-29 | UI mockups from Claude Design, and the CSS for the dark theme, bundled Barlow fonts and tabs | Checked at desktop and phone width, which turned up a weekly chart with its days out of order and a step link that didn't reopen the Morning tab; both fixed and tested |
| 11-30 | HTML/CSS markup for the bar, ring and weekly charts. Diagnosed why our stylesheet wasn't showing up (Streamlit's HTML filter was dropping it) | All tests pass, plus a new test that the stylesheet survives; tests also caught a first version of sign-up that lost answers |
