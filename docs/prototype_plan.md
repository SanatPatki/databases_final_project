# Rested | Prototype implementation plan

**CS3200 · Group 29 · Fall 2026**  
**Team:** Rishi Duvvuru, Vibhu Gangina, Nikhil Vanama, Sanat Patki

Build a local Streamlit app backed by MySQL 8. The presentation should answer one student's question: **“I have an exam tomorrow. When should I go to bed, and how has this week gone?”** Let the audience watch the answer change after a real database write. Then switch to a semester of simulated records to show what the same schema can answer across students.

## What counts toward the grade

Rested follows Prof. Rachlin’s **application prototype** track. Mock data, including AI-generated records, is allowed. The guidelines expect roughly 7–10 or more tables including join tables, and five or six substantial queries. The proposal commits to 18 tables and six queries. There is no minimum row count. Generate enough variety for each query to show a meaningful comparison. Use the proposal’s primary reference sources and keep Kaggle out of the data pipeline. Stored programs are optional for the course. Keep the proposed function and trigger because both have visible effects in the demo.

| Rubric category | Weight | Evidence Group 29 should prepare |
|---|---:|---|
| Motivation and significance | 25% | Open with a familiar decision during exam week. Explain why an earlier exam changes tonight’s plan and why a student might want to compare habits over time. Use the studies cited in the proposal for background. |
| Presentation | 25% | Prepare six readable slides, including a dedicated EER slide. Capture the app’s before/after states so the submitted PDF tells the whole story on its own. |
| Database design | 25% | Show section-level enrollment, keys and cardinalities, and the Checkin specialization. Explain how one student can take several sections and submit distinct morning and evening records on the same date. |
| Functionality and capability | 25% | Demonstrate one persisted diary, one trigger-generated alert and one recalculated bedtime. Supply executable SQL and actual result rows for all six analytical questions. |

## Start with one reproducible student

Use a fictional student enrolled in a section with a 10:00 AM Wednesday class. Set the demo clock to Tuesday, October 20, 2026, the target to eight hours, and the chronotype to neutral. Seed Sunday and Monday morning diaries with 345 and 350 minutes of sleep. Leave Tuesday morning open for the presenter. Keep this fixture in a separate demo database cloned from the simulated dataset so a reset can never touch pilot entries.

| Presenter action | Expected result |
|---|---|
| Open Today | The next commitment is Wednesday’s 10:00 AM class. A 60-minute wake-up buffer gives a 9:00 AM wake time and a 1:00 AM Wednesday bedtime. Display both date and time. |
| Enter a Tuesday diary with bedtime Tuesday 12:40 AM, wake Tuesday 6:45 AM, 15 minutes to fall asleep and 10 awake overnight | 365 minutes in bed minus 25 awake gives **340 minutes asleep (5h 40m)**. The three logged nights now total **6h 45m below target**. |
| Open the new supportive alert, then refresh | Exactly one alert links to the seeded Northeastern resource. The same diary and alert survive a refresh. |
| Add an 8:00 AM Wednesday exam in the student's section and recalculate | The exam becomes the earliest commitment. Wake time moves to 7:00 AM and bedtime to **11:00 PM Tuesday**. The recommendation history retains both calculations. |

## What to build

| Streamlit page | Inputs and behavior |
|---|---|
| **Today** | Student selector, demo date, earliest next-day commitment, suggested bedtime, last seven nights of sleep against target, total observed shortfall, count of logged nights, and latest alert. Leave gaps visible on the chart. |
| **Schedule & profile** | Save pseudonym, date of birth, chronotype, target and section enrollments. List recurring meetings and dated assessments. Allow adding an exam with a section, date and start time. Validate the chosen target against the applicable age guideline. |
| **Daily log** | Morning form collects bed/wake timestamps, latency, awakening count, awake minutes, quality and sleepiness. Evening form collects stress, mood, exam worry, exercise, nap minutes, last meal time and study minutes by enrolled course. A beverage button adds one serving at a timestamp. Show a saved summary and handle duplicate submission. |
| **Insights** | Six saved SQL questions, a pilot/simulated selector, chart or small result table, observation counts and one plain-language interpretation. Default to Q3 for the talk. Disable cohort comparisons when a group has no eligible observations. |

Use Python, Streamlit, a MySQL connector and pandas for rendering query results. Run app and DB locally. Keep SQL in versioned files so the team can open the exact view, trigger and query in Workbench during Q&A. Defer accounts, wearable sync, push notifications and deployment until the local walkthrough passes.

## Database contract

Retain all **18 tables** from the proposal. Use integer primary keys, foreign keys on every relationship and InnoDB transactions. The four relationship tables are Enrollment, Assessment_Result, Study_Log and Caffeine_Log.

| Tables | Keys and fields that drive the demo |
|---|---|
| Student, Course, Section, Enrollment | Student holds pseudonym, DOB, chronotype, target minutes and required data_source (pilot or simulated). Each section belongs to a course and semester. Enrollment is unique per student and section. |
| Class_Meeting, Assessment, Assessment_Result | A meeting belongs to a section and has weekday, local start time and semester bounds. An assessment belongs to a section and has type, start timestamp and positive points possible. A result is unique per assessment and student. Validate enrollment and earned points on entry. |
| Checkin, Morning_Checkin, Evening_Checkin | Parent key is checkin_id with UNIQUE(student_id, log_date, kind). Each subtype uses that same ID as its PK/FK. Insert parent and matching subtype in one transaction. Morning log_date is the wake date. Use full local timestamps across midnight, 1–5 rating checks and bounds on awake minutes. |
| Study_Log, Beverage, Caffeine_Log | Study_Log links an evening check-in to an enrolled section with minutes. Beverage stores serving size, mg per serving and reference. Caffeine_Log links student and beverage with timestamp and servings, allowing several drinks per day. |
| Bedtime_Recommendation, Sleep_Guideline | Store calculation time, target night, commitment time, input settings and suggested bedtime for each explicit calculation. Store guideline age bands, supported target bounds and source. A reference stating only a minimum can have a null upper bound. |
| Campus_Resource, Alert_Rule, Alert | Resource holds display name and URL. Rule holds duration threshold, streak length and resource FK. Alert records student, rule and triggering wake date with a unique constraint across those three fields. |

**SQL behavior to implement first**

1. Create a nightly view with one row per morning diary. Compute sleep minutes as minutes between bed and wake minus latency and awake minutes overnight. Reject a wake before bedtime or a negative result. Compute shortfall as the greater of zero and target minus sleep. Sum over the selected seven wake dates and display coverage as logged nights out of seven. Derive age on the relevant date from DOB.
2. Expand enrolled meetings for tomorrow’s weekday within the semester and union them with tomorrow’s enrolled assessments. Select the earliest timestamp. Pass it, the sleep target and chronotype to a bedtime function. Proposed demo convention: subtract a 60-minute morning buffer and the target, then allow 15 additional minutes to wind down for a night owl. Label this as a configurable planning assumption. With no commitment, show a free morning and request a preferred wake time before calculating. Save on explicit calculation only.
3. Add an AFTER INSERT trigger on Morning_Checkin. Look up the active rule, read the preceding dated morning records and insert one alert when the new record first reaches the configured streak. For the demo, “consecutive” means consecutive wake dates. A missing date or a night of at least six hours breaks the streak. A fourth short night keeps the same alert. In the first release accept new morning logs in chronological order per student, serialize writes on the student row and keep submitted morning diaries read-only. This keeps streak history consistent. Load seed diaries oldest first.
4. Use parameterized SQL in Streamlit. Roll back the whole form if its child row fails. Filter the selected data source before aggregation and scope individual views by student ID. Index logs by student/date and assessments by section/start time.

## Data and query plan

Load reference rows first. Record the source URL, serving or age band, and retrieval date for CDC/AASM guidance, USDA FoodData Central drinks and Northeastern health/counseling resources. Verify each row against its source during implementation. Keep pilot collection as a separate, voluntary 2–3 week track under pseudonyms. Show pilot results only for records actually collected. A fresh setup should run the entire demo offline with simulated data.

Generate 100 students ages 18–23 across 12 weeks, about 25 courses, 1–2 sections per course, four enrollments per student and 3–4 assessments per course represented on each offered section's calendar. Fix the random seed and assign 35 steady sleepers, 25 crammers, 25 night owls and 15 early risers/athletes. Generate schedules and underlying night-level behavior first, then scores and diary responses, then drop 10–20% of check-ins preferentially after short nights and around exams. Apply a separate dropout cutoff to a subset of students. Document the realized missing rate and dropout count.

| Query | Implementation and figure | Acceptance check on simulated data |
|---|---|---|
| Q1 · Pre-exam sleep and scores | One row per student/exam. Compare score percentage minus that student's mean exam percentage with (a) mean sleep across the seven wake dates ending on exam day and (b) exam-morning sleep. Show paired plots on the same eligible exams. | Require ≥4 logged nights, exam-morning data and ≥2 scored exams per student. Generator gives week-long shortfall a larger score penalty than a single short night. |
| Q2 · Who fell below target? | For the previous Monday–Sunday, list students whose mean logged sleep falls below target. Compare the fraction below target among night owls enrolled in a pre-9 AM meeting versus other students. | Require ≥4 nights. Show both denominators and check that the seeded night-owl/early-class group has a higher rate. |
| Q3 · Caffeine and sleep latency | Pair each diary with drinks after the previous wake and before this bedtime. Flag caffeine after 2 PM on the waking day, including after-midnight drinks before bed. Compare mean latency on late-use and earlier-only nights within students. | Keep nights without logged drinks separate. Require both caffeine categories per student and average the paired differences. Seeded late-use nights should have longer latency. |
| Q4 · Assessment load | Count distinct enrolled assessments per student/week, including zero. Pre-aggregate diaries separately, then join. Compare mean sleep, stress and worry for heavy weeks (≥2 assessments) versus lighter weeks. | Verify a week with two assessments and five diaries still counts two assessments. Expect shorter sleep and higher stress/worry in seeded heavy weeks. |
| Q5 · Bedtime regularity | Convert each bedtime to minutes since the preceding noon to handle midnight. Per student/week compute bedtime standard deviation and mean quality with ≥4 nights. Plot spread against quality. | 11:55 PM and 12:05 AM should differ by 10 minutes. More variable seeded weeks should tend toward lower quality. |
| Q6 · Repeated short sleep and stress | In a selected seven-day window count wake dates with <6 hours and same-date evening stress or worry ≥4/5. List students with ≥3 matched dates and show matched-day count. | Count each date once even when both ratings are high. An absent evening diary is unknown. The live alert remains a separate sleep-only rule. |

Label simulated charts **“Patterns built into the generator.”** Show the eligible sample size alongside each result, including empty results. Treat missing diaries as unknown. The proposed thresholds above are analysis choices the team can revise before collecting pilot data.

## Build order for four teammates

| Milestone | Work split and handoff | Done when |
|---|---|---|
| 1 · Agree on the fixture | Together, freeze table keys, local dates, units and the four expected demo outcomes above. One teammate owns schema/stored programs, one seed data, one Streamlit and one analytics/demo verification. | Everyone can rebuild a disposable MySQL database from numbered SQL files. |
| 2 · Finish the live path | Database and seed owners load one student and two mornings. App owner wires Today, morning form and exam entry. Analytics owner checks results independently in SQL. | A clean reset reproduces the alert and both bedtimes. A duplicate click leaves counts unchanged. |
| 3 · Fill out the semester | Seed owner adds reference rows and full generator. App owner adds evening, study and caffeine forms. Analytics owner implements Q1–Q6. Database owner reviews constraints, indexes and sample counts. | Each query has a hand-checked small fixture and returns the expected direction on the fixed simulation. Pilot/simulated filters never mix rows. |
| 4 · Rehearse and freeze | Add setup instructions, a demo-only reset command, short AI-use log, EER diagram and screenshots from the working build. Run two fresh rehearsals on the presentation laptop. | A second teammate can start the app, perform the walkthrough and reset it using the README alone. |

Suggested repository layout: app.py and pages/ for Streamlit, db/ for schema, views, routines and triggers, queries/ for the six named SQL files, scripts/ for seeding and demo reset, and docs/ for the EER diagram, AI-use log and presentation notes. Define one startup path in the README: start local MySQL, apply numbered SQL files, seed, then run `streamlit run app.py`.

## Six-slide presentation

The handout calls for about five or six slides. Five minutes is a rehearsal target chosen by the team plan. Adjust the pacing if the instructor supplies a time slot.

| Slide | Time | What the audience sees and hears |
|---|---|---|
| 1 · Why Rested? | 0:00–0:35 | A student expects a 10 AM class and learns of an 8 AM exam. Introduce the decision the app helps them make. |
| 2 · How the database represents a student’s week | 0:35–1:20 | Dedicate the slide to a readable EER diagram of the implemented schema. Group the 18 tables by purpose, label PKs/FKs and cardinalities, and show the morning/evening specialization. Trace the path from Student through Enrollment to a section’s assessments. |
| 3 · The third short night | 1:20–2:15 | Show the morning form and resulting dashboard. Submit the fixture diary live if time permits. Point to the calculated 5h 40m and the single alert. |
| 4 · Tomorrow’s exam changes tonight’s plan | 2:15–3:05 | Show recommendation history before and after adding the exam. Explain how comparing class and assessment start times moves bedtime two hours earlier. |
| 5 · What can the database tell us? | 3:05–4:15 | Use the actual Q3 result. Show the two latency values, units, eligible student count and simulated-data label. Explain the within-student comparison and why linking a drink to the correct night matters. |
| 6 · What we learned and how we used AI | 4:15–5:00 | Explain what the simulated result demonstrates and any limits of the pilot. Give a concrete example of AI assistance and the check a teammate performed, such as testing generated SQL on a hand-calculated overnight diary. Report only work actually done. |

## Group 29 submission checklist

| File | Contents and final check |
|---|---|
| `group29_queries_and_output.pdf` | Submit this PDF individually. Give Q1–Q6 one section each. Put the English question in a SQL comment immediately above the complete query, then show the output from running that query against the frozen dataset. Include the selected dates, data source, units and row labels. Design compact outputs that fit on the page. Run the same SQL used by Insights and check that its counts match the dashboard. |
| `group29_presentation.pdf` | Submit the six slides as a separate PDF. Open the export at presentation size and verify that the EER labels, screenshots and chart values are legible. |
| Supporting code ZIP | Suggested filename: `group29_code.zip`. Include app, SQL, seed generator, reference data, dependency list, README and AI-use log. Have a second teammate unzip it and reproduce the demo and query outputs. |
| Database backup ZIP, if manageable | Suggested filename: `group29_database.zip`. Dump the reproducible demo database, including views, functions and triggers. Restore into a fresh database and rerun the demo checks. Use simulated records for the shared backup. |

The submission owner uploads both PDFs separately, adds the supporting archive(s), and verifies that **Rishi Duvvuru, Vibhu Gangina, Nikhil Vanama and Sanat Patki** all appear on the group submission. A second teammate checks the uploaded filenames and opens both PDFs before the posted deadline. The guidelines rule out late email submissions.

If time is tight, use a shared table renderer for the six queries and spend the remaining time on readable query outputs and the EER slide. Keep screenshots from the rehearsed demo in slides 3 and 4 so the presentation still works offline if the app fails.
