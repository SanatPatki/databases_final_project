# Sources

All sources were retrieved on **2026-11-28** with the Firecrawl connector (`firecrawl_research_*` for papers, `firecrawl_scrape` for web pages). Quotes are short excerpts. Numbers marked *derived* are our own arithmetic on the source's figures.

## Okano et al. 2019: sleep and grades

Okano K, Kaczmarzyk JR, Dave N, Gabrieli JDE, Grossman JC. *Sleep quality, duration, and consistency are associated with better academic performance in college students.* npj Science of Learning 4:16 (2019).
URL: https://doi.org/10.1038/s41539-019-0055-z (full text: https://pmc.ncbi.nlm.nih.gov/articles/PMC6773696/)

Used for: Q1 and Q5 effect sizes in `scripts/seed_simulated.py`, and the motivation slide.

- Sample: 88 of 100 MIT students in an introductory chemistry class completed the study (mean age 18.19). Sleep was measured with Fitbit Charge HR, and overall score was the sum of 8 quizzes and 3 midterms.
- Mean sleep over the semester was **7 h 8 min**. The SD of all sleep samples was 1 h 48 min; the SD of per-student means was **41 min**.
- Mean sleep duration vs overall score: **r = 0.38**. Sleep quality: **r = 0.44**. Sleep inconsistency (SD of daily duration): **r = −0.36**.
- Night before a test: "no significant correlations" for midterms (**all rs < 0.20**). For quizzes, rs ran from 0.01 to 0.26, none significant.
- Week before a quiz: significant on 3 of 8 quizzes (**rs 0.3–0.4**). Month before a midterm: **rs 0.25–0.34**.
- Duration, quality and inconsistency together explain **24.44%** of variance in overall score.
- Inconsistency vs quality: **r = −0.51** in males; not significant in females (r = 0.29).
- Students who went to bed before the median bedtime averaged 77.25% (SD 13.71); those after averaged 70.68% (SD 11.01). *Derived:* the overall score SD is about 13 points.
- The authors note the findings come from one MIT course and that Fitbit's quality score is unvalidated.

## von der Embse et al. 2018: test anxiety

von der Embse N, Jester D, Roy D, Post J. *Test anxiety effects, predictors, and correlates: A 30-year meta-analytic review.* Journal of Affective Disorders 227:483–493 (2018). doi:10.1016/j.jad.2017.11.048
URL: https://pubmed.ncbi.nlm.nih.gov/29156362/ (abstract only; the full text is paywalled)

Used for: the motivation slide, and as directional support for Q4/Q6 (assessment-heavy weeks raise exam worry).

- Meta-analysis of **238 studies** from 1988 onward.
- Test anxiety was "significantly and negatively related" to standardized tests, university entrance exams and GPA.
- "Perceived difficulty of the test and the high-stakes nature" of a test were related to higher test anxiety.
- The magnitude of the relationships was "in the small to moderate range". The abstract gives no pooled effect sizes, so no generator constant is calibrated to this paper.

## CDC: About Sleep

URL: https://www.cdc.gov/sleep/about/index.html (page dated May 15, 2024; last reviewed November 20, 2023)

Used for: the `Sleep_Guideline` rows in `db/005_reference_data.sql`, and the direction of the Q3 caffeine pattern.

| Age group | Age | Recommended |
|---|---|---|
| Teen | 13–17 years | 8–10 hours |
| Adult | 18–60 years | 7 or more hours |

- These match our rows: 13–17 → 480–600 min, and 18–60 → at least 420 min with no upper bound.
- Habits list: "Avoiding caffeine in the afternoon or evening."
- The page cites Paruthi et al. 2016 for teens and Watson et al. 2015 for adults (both below).

## AASM/SRS adult consensus statement (Watson et al. 2015)

Watson NF, Badr MS, Belenky G, et al. *Recommended Amount of Sleep for a Healthy Adult: A Joint Consensus Statement of the AASM and SRS.* Sleep 38(6):843–844 (2015).
URL: https://pmc.ncbi.nlm.nih.gov/articles/PMC4434546/

Used for: the adult `Sleep_Guideline` row, which matches.

- "Adults should sleep 7 or more hours per night on a regular basis."
- The recommendation covers ages **18 to 60**.
- Sleeping more than 9 hours "may be appropriate for young adults". This is why the adult row has no upper bound (`max_minutes` NULL).

## AASM pediatric consensus statement (Paruthi et al. 2016)

Paruthi S, Brooks LJ, D'Ambrosio C, et al. *Recommended Amount of Sleep for Pediatric Populations: A Consensus Statement of the AASM.* J Clin Sleep Med 12(6):785–786 (2016).
URL: https://pmc.ncbi.nlm.nih.gov/articles/PMC4877308/

Used for: the teen `Sleep_Guideline` row, which matches.

- "Teenagers 13 to 18 years of age should sleep 8 to 10 hours per 24 hours."
- The band overlaps with the adult band at age 18. We follow CDC's split instead (teen 13–17, adult 18+), so every age maps to exactly one row.

## USDA FoodData Central: beverages

Used for: the `Beverage` rows (caffeine per serving = caffeine per 100 g × portion grams ÷ 100).

The FDC web app (`fdc.nal.usda.gov/fdc-app.html#/food-details/<id>/nutrients`, the link stored in `source_url`) is a single-page app and returned nothing to the scraper. We read the same records from the FDC API instead: `https://api.nal.usda.gov/fdc/v1/food/<fdc_id>`. All six are SR Legacy records published 4/1/2019.

| Our name | fdc_id | FDC description | Caffeine mg/100 g | Portion used | Per serving | Status |
|---|---|---|---:|---|---:|---|
| Brewed coffee | 171890 | Beverages, coffee, brewed, prepared with tap water | 40 | 1 cup (8 fl oz) = 237 g | 94.8 | matches |
| Espresso | 171891 | Beverages, coffee, brewed, espresso, restaurant-prepared | 212 | 1 fl oz = 29.6 g | 62.8 | matches |
| Black tea | 173227 | Beverages, tea, black, brewed, prepared with tap water | 20 | 1 cup (8 fl oz) = 237 g | 47.4 | matches |
| Green tea | 171917 | Beverages, tea, green, brewed, regular | 12 | 1 cup = 245 g | 29.4 | number matches. FDC's portion is "cup", not "cup (8 fl oz)", so the label is now "1 cup" |
| Cola | 174852 | Beverages, carbonated, cola, regular | 9 | can or bottle (12 fl oz) = **370 g** | **33.3** | **corrected**: we had 368 g and 33.1 mg |
| Energy drink | 171937 | Beverages, Energy drink, ROCKSTAR | 33 | can = 480 g | 158.4 | matches. Note that this is one brand, and FDC marks its caffeine as "Calculated or imputed" |

## Northeastern: Find@Northeastern

URL: https://healthandwellness.northeastern.edu/findnortheastern/ (the old address, `healthandwellness.sites.northeastern.edu/findnortheastern/`, now redirects here)

Used for: the `Campus_Resource` row linked by the alert rule.

- "Free confidential mental health care and resources are available through Find@Northeastern."
- 24/7 urgent support for full-time students through Uwill: **+1.877.233.9477** (US).
- Unlimited free virtual counseling (Uwill) and Togetherall, an anonymous peer-support community.
- Change: the stored URL now points to the post-redirect address. The description already matched.

## Northeastern: University Health and Counseling Services (UHCS)

URLs: https://uhcs.northeastern.edu/ and https://uhcs.northeastern.edu/services/mental-health-visits-at-uhcs/

Used for: two `Campus_Resource` rows. Both match.

- "Medical and mental health care for Northeastern's Boston campus." Phone: **617.373.2772**.
- Mental health page: "You can schedule an appointment in advance or visit without an appointment during drop-in hours". Drop-in hours: Mon–Fri 11:00 AM–2:00 PM and Tue/Thu 5:00–7:30 PM.

## Carney et al. 2012: Consensus Sleep Diary

Carney CE, Buysse DJ, Ancoli-Israel S, et al. *The Consensus Sleep Diary: Standardizing Prospective Sleep Self-Monitoring.* Sleep 35(2):287–302 (2012).
URL: https://pmc.ncbi.nlm.nih.gov/articles/PMC3250369/

Used for: the morning form (`pages/3_Daily_log.py`) and `Morning_Checkin`.

The core diary (CSD-Core) asks:

| CSD-Core item | Our field |
|---|---|
| What time did you get into bed? / What time did you try to fall asleep? | `bed_time` (one field; we don't separate the two) |
| How long did it take you to fall asleep? | `latency_min` |
| How many times did you wake up, not counting your final awakening? | `awakenings` |
| In total, how long did these awakenings last? | `awake_min` |
| What time was your final awakening? | `wake_time` |
| What time did you get out of bed for the day? | not collected |
| Quality of sleep: 1 very poor … 5 very good | `quality` (same 1–5 anchors) |

- Sleepiness (1–5) is our own addition, not a CSD-Core item.
- The diary was developed "primarily for the purposes of insomnia research".
- Our `sleep_min` (time in bed minus latency minus awake time) approximates CSD total sleep time. Because we merge "into bed" with "tried to sleep" and skip "out of bed", it slightly overstates sleep for anyone who lies in bed awake before trying to sleep.

## Generator tuning (`scripts/seed_simulated.py`)

The table compares generator output with Okano. We measured it on a disposable database seeded with `SEED = 3200`. Only the Q1 and Q5 constants changed. Night-level sleep is unchanged, so Q2, Q3, Q4 and Q6 are unaffected.

| Constant | Before | After | Basis |
|---|---:|---:|---|
| `SCORE_PCT_PER_WEEK_DEFICIT_HOUR` | 10.0 | 7.0 | Okano r = 0.38. *Derived* slope: 0.38 × ~13 pts ÷ 41 min ≈ 7 pts/h |
| `SCORE_PCT_PER_NIGHT_DEFICIT_HOUR` | 1.0 | 0.0 | Okano: no night-before relation (rs < 0.20) |
| `SCORE_NOISE_SD` | 4.0 | 10.0 | Planning assumption, chosen so the realized r lands near Okano's |
| `QUALITY_PER_BED_SD_HOUR` | 1.0 | 0.4 | Okano inconsistency vs quality r = −0.51 (males) |

| Measure | Okano | Before | After |
|---|---|---:|---:|
| r(exam %, mean sleep over 7 nights before) | 0.3–0.4 (week before quizzes) | 0.66 | 0.37 |
| r(exam %, exam-morning sleep) | < 0.20, n.s. | 0.50 | 0.24 (within student 0.08) |
| r(student mean sleep, mean score) | 0.38 | 0.62 | 0.41 |
| r(student sleep-duration SD, mean score) | −0.36 | −0.55 | −0.37 |
| r(student sleep-duration SD, mean quality) | −0.51 (males) | −0.61 | −0.53 |
| Mean sleep; SD of student means | 7 h 8 min; 41 min | 7.64 h; 37 min | unchanged |

The remaining constants have no size in any cited source. Each is marked as a planning assumption in the file. For three of them a source gives only the direction: CDC for late caffeine (Q3), and von der Embse for exam weeks raising worry (Q4/Q6).
