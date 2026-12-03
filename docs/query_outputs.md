# Group 29 · Rested · Q1-Q6 queries and output

Database `rested`, generated 2026-12-03 14:19 by `scripts/export_queries.py` with each file's default parameters. The Insights page runs the identical SELECT.

## Q1 · Pre-exam sleep and exam scores

```sql
-- Q1 · Pre-exam sleep and exam scores
-- Question: When a student scores above or below their own average exam percentage, how is that related to
--   (a) their mean sleep over the 7 wake dates ending on exam day and (b) their sleep on the exam morning?
--   Both measures are compared on the same eligible exams.
-- Research: Okano et al. 2019 (88 MIT students, Fitbit): sleep over the week before a quiz went with scores
--   (r = 0.3-0.4) but the night before a test did not (all r < 0.20). Creswell et al. 2023 (557 first-years):
--   each extra hour of nightly sleep early in term went with +0.07 end-of-term GPA.
-- Eligible exam: a scored exam with >= @min_nights logged nights among the 7 wake dates ending on exam day
--   and a morning diary on the exam date. Eligible student: >= 2 eligible exams.
-- score deviation = exam percentage - the student's mean percentage over their eligible exams (percentage points).
-- Output: one row per sleep measure. slope = least-squares change in score deviation per extra hour of sleep;
--   dev_short_pp / dev_other_pp = mean deviation when that measure is below / at or above @short_min minutes.
-- Run in MySQL Workbench as-is: the SET lines are the parameters (the Insights page overrides them).

SET @data_source = 'simulated';  -- 'simulated' or 'pilot'
SET @min_nights = 4;             -- logged nights required among the 7 wake dates
SET @short_min = 360;            -- a measure below this many minutes counts as short

WITH sleep AS (            -- nightly sleep of the selected data source only
  SELECT n.student_id, n.log_date, n.sleep_min
  FROM v_nightly_sleep n
  WHERE n.data_source = @data_source
),
exam AS (                  -- one row per scored exam of an enrolled student
  SELECT r.student_id, a.assessment_id, DATE(a.starts_at) AS exam_date,
         100 * r.points_earned / a.points_possible AS score_pct
  FROM Assessment_Result r
  JOIN Assessment a ON a.assessment_id = r.assessment_id AND a.assessment_type = 'exam'
  JOIN Enrollment e ON e.student_id = r.student_id AND e.section_id = a.section_id
  JOIN Student s    ON s.student_id = r.student_id
  WHERE s.data_source = @data_source
),
exam_sleep AS (            -- sleep in the 7 wake dates ending on exam day; keeps eligible exams only
  SELECT x.student_id, x.assessment_id, x.score_pct,
         COUNT(*)                                                  AS nights,
         AVG(n.sleep_min)                                          AS week_sleep_min,
         MAX(CASE WHEN n.log_date = x.exam_date THEN n.sleep_min END) AS morning_sleep_min
  FROM exam x
  JOIN sleep n ON n.student_id = x.student_id
              AND n.log_date BETWEEN x.exam_date - INTERVAL 6 DAY AND x.exam_date
  GROUP BY x.student_id, x.assessment_id, x.score_pct
  HAVING nights >= @min_nights AND morning_sleep_min IS NOT NULL
),
centered AS (              -- deviation from the student's own mean over eligible exams
  SELECT es.*,
         es.score_pct - AVG(es.score_pct) OVER (PARTITION BY es.student_id) AS dev_pp,
         COUNT(*) OVER (PARTITION BY es.student_id)                        AS exams_of_student
  FROM exam_sleep es
),
obs AS (                   -- the same eligible exams under both sleep measures
  SELECT '7-night mean' AS measure, student_id, week_sleep_min / 60 AS sleep_h, week_sleep_min AS sleep_min, dev_pp
  FROM centered WHERE exams_of_student >= 2
  UNION ALL
  SELECT 'Exam morning', student_id, morning_sleep_min / 60, morning_sleep_min, dev_pp
  FROM centered WHERE exams_of_student >= 2
)
SELECT m.measure,
       COUNT(DISTINCT o.student_id)                                         AS n_students,
       COUNT(o.student_id)                                                  AS n_exams,
       ROUND(AVG(o.sleep_h), 2)                                             AS mean_sleep_h,
       CAST(COALESCE(SUM(o.sleep_min < @short_min), 0) AS SIGNED)           AS n_short,
       ROUND(AVG(CASE WHEN o.sleep_min <  @short_min THEN o.dev_pp END), 1) AS dev_short_pp,
       ROUND(AVG(CASE WHEN o.sleep_min >= @short_min THEN o.dev_pp END), 1) AS dev_other_pp,
       ROUND((COUNT(o.student_id) * SUM(o.sleep_h * o.dev_pp) - SUM(o.sleep_h) * SUM(o.dev_pp))
             / NULLIF(COUNT(o.student_id) * SUM(o.sleep_h * o.sleep_h) - SUM(o.sleep_h) * SUM(o.sleep_h), 0), 2)
                                                                            AS slope_pp_per_hour
FROM (SELECT '7-night mean' AS measure, 1 AS ord UNION ALL SELECT 'Exam morning', 2) m
LEFT JOIN obs o ON o.measure = m.measure
GROUP BY m.measure, m.ord
ORDER BY m.ord;
```

**Parameters used:** @data_source = simulated, @min_nights = 4, @short_min = 360 (data source: simulated)  
**Units and row labels:** Rows: sleep measure over the same eligible exams. Sleep in hours; score deviation in percentage points from the student's own mean exam %; slope in points per extra hour of sleep.

**Output** (2 rows):

| measure | n_students | n_exams | mean_sleep_h | n_short | dev_short_pp | dev_other_pp | slope_pp_per_hour |
|---|---|---|---|---|---|---|---|
| 7-night mean | 100 | 936 | 7.5 | 28 | -2.3 | 0.1 | 2.19 |
| Exam morning | 100 | 936 | 6.65 | 259 | 0 | 0 | 0.42 |

*On 936 exams from 100 students, each extra hour of 7-night mean sleep went with +2.2 points versus the student's own average, compared with +0.4 points per hour of exam-morning sleep.*

**Published finding:** Okano et al. 2019 (88 MIT students, Fitbit): sleep over the week before a quiz went with scores (r = 0.3-0.4) but the night before a test did not (all r < 0.20). Creswell et al. 2023 (557 first-years): each extra hour of nightly sleep early in term went with +0.07 end-of-term GPA.

## Q2 · Who fell below target?

```sql
-- Q2 · Who fell below target?
-- Question: In the Monday-Sunday week starting @week_start, which students' mean logged sleep fell below their
--   own nightly target, and is that more common among night owls enrolled in a class meeting that starts
--   before 9:00 AM than among all other students?
-- Research: Yeo et al. 2023 (181 students, actigraphy): before 08:00 classes students went to bed only 23 min
--   earlier but woke 1.67 h earlier, so they slept 1.16 h less than on days without class.
-- Eligible student: >= @min_nights logged nights (wake dates) in the week. Missing nights are unknown, not zero.
-- "Pre-9 AM class": an enrolled section has a Class_Meeting starting before @early_before whose semester bounds
--   overlap the week. Output: one row per group, with the eligible denominator and the below-target students.
-- Run in MySQL Workbench as-is: the SET lines are the parameters (the Insights page overrides them).

SET @data_source = 'simulated';  -- 'simulated' or 'pilot'
SET @week_start = '2026-10-12';  -- a Monday; the week covers wake dates Monday to Sunday
SET @min_nights = 4;             -- logged nights required in the week
SET @early_before = '09:00:00';  -- a meeting starting before this time is an early class

WITH week_sleep AS (       -- per-student mean sleep in the week, selected data source only
  SELECT n.student_id, COUNT(*) AS nights, AVG(n.sleep_min) AS mean_sleep_min, MAX(n.target_min) AS target_min
  FROM v_nightly_sleep n
  WHERE n.data_source = @data_source
    AND n.log_date BETWEEN @week_start AND @week_start + INTERVAL 6 DAY
  GROUP BY n.student_id
  HAVING nights >= @min_nights
),
eligible AS (
  SELECT w.student_id, w.mean_sleep_min, w.target_min, s.pseudonym,
         CASE WHEN s.chronotype = 'night_owl'
                   AND EXISTS (SELECT 1
                               FROM Enrollment e
                               JOIN Class_Meeting cm ON cm.section_id = e.section_id
                               WHERE e.student_id = s.student_id
                                 AND cm.start_time < @early_before
                                 AND cm.first_date <= @week_start + INTERVAL 6 DAY
                                 AND cm.last_date  >= @week_start)
              THEN 'Night owl with pre-9 AM class' ELSE 'All other students' END AS student_group
  FROM week_sleep w
  JOIN Student s ON s.student_id = w.student_id
)
SELECT g.student_group,
       COUNT(e.student_id)                                   AS n_students,
       CAST(COALESCE(SUM(e.mean_sleep_min < e.target_min), 0) AS SIGNED) AS n_below_target,
       ROUND(100 * AVG(e.mean_sleep_min < e.target_min), 1)  AS pct_below,
       ROUND(AVG(e.mean_sleep_min))                          AS mean_sleep_min,
       GROUP_CONCAT(CASE WHEN e.mean_sleep_min < e.target_min THEN e.pseudonym END
                    ORDER BY e.pseudonym SEPARATOR ', ')     AS students_below_target
FROM (SELECT 'Night owl with pre-9 AM class' AS student_group, 1 AS ord
      UNION ALL SELECT 'All other students', 2) g
LEFT JOIN eligible e ON e.student_group = g.student_group
GROUP BY g.student_group, g.ord
ORDER BY g.ord;
```

**Parameters used:** @data_source = simulated, @week_start = 2026-10-12, @min_nights = 4, @early_before = 09:00:00 (data source: simulated)  
**Units and row labels:** Rows: student group. n_students = eligible students (denominator); pct_below in %; mean_sleep_min in minutes per logged night.

**Output** (2 rows):

| student_group | n_students | n_below_target | pct_below | mean_sleep_min | students_below_target |
|---|---|---|---|---|---|
| Night owl with pre-9 AM class | 18 | 14 | 77.8 | 423 | sim016, sim022, sim023, sim025, sim028, sim032, sim044, sim047, sim051, sim052, sim056, sim057, sim062, sim093 |
| All other students | 79 | 54 | 68.4 | 458 | sim002, sim004, sim005, sim006, sim008, sim010, sim013, sim014, sim017, sim019, sim020, sim021, sim024, sim026, sim031, sim033, sim034, sim035, sim036, sim037, sim039, sim042, sim043, sim045, sim049, sim050, sim053, sim054, sim055, sim059, sim060, sim061, sim063, sim067, sim074, sim075, sim077, sim078, sim079, sim080, sim081, sim082, sim084, sim085, sim086, sim089, sim090, sim092, sim094, sim095, sim097, sim098, sim099, sim100 |

*78% of 18 night owls with a pre-9 AM class averaged below their sleep target that week, versus 68% of 79 other students.*

**Published finding:** Yeo et al. 2023 (181 students, actigraphy): before 08:00 classes students went to bed only 23 min earlier but woke 1.67 h earlier, so they slept 1.16 h less than on days without class.

## Q3 · Caffeine timing and sleep latency

```sql
-- Q3 · Caffeine timing and sleep latency
-- Question: Within the same students, do nights after late caffeine take longer to fall asleep than nights
--   after earlier-only caffeine?
-- Research: Gardiner et al. 2023 meta-analysis: caffeine lengthened time to fall asleep by 9.1 min and cut
--   total sleep by 45 min; a cup of coffee should come at least 8.8 h before bed.
-- Each morning diary is paired with the caffeinated drinks logged after the previous wake time and before this
--   bedtime. The previous wake comes from the diary on the previous wake date; if that diary is missing the
--   drink window is unknown and the night is skipped.
-- Late = any drink after @late_after on the waking day (the day before the wake date), which includes drinks
--   after midnight before bed. Earlier only = drinks, none late. Nights with no logged drink are kept separate.
-- Eligible student: has both late and earlier-only nights. Every row uses those students only; latency is the
--   mean of per-student means (minutes), and paired_diff_min is the mean within-student difference late - earlier.
-- Run in MySQL Workbench as-is: the SET lines are the parameters (the Insights page overrides them).

SET @data_source = 'simulated';  -- 'simulated' or 'pilot'
SET @late_after = '14:00:00';    -- caffeine after this time on the waking day is late

WITH night AS (            -- diaries whose previous wake date is also logged, with the drink window
  SELECT cur.checkin_id, cur.student_id, cur.latency_min,
         prev.wake_time                                    AS window_start,
         cur.bed_time                                      AS window_end,
         TIMESTAMP(cur.log_date - INTERVAL 1 DAY, @late_after) AS late_from
  FROM v_nightly_sleep cur
  JOIN v_nightly_sleep prev ON prev.student_id = cur.student_id
                           AND prev.log_date = cur.log_date - INTERVAL 1 DAY
  WHERE cur.data_source = @data_source
),
classified AS (            -- one row per night: late / earlier / none
  SELECT n.student_id, n.checkin_id, n.latency_min,
         CASE WHEN COUNT(k.caffeine_id) = 0 THEN 'none'
              WHEN SUM(k.consumed_at > n.late_from) > 0 THEN 'late'
              ELSE 'earlier' END AS category
  FROM night n
  LEFT JOIN (Caffeine_Log k JOIN Beverage b ON b.beverage_id = k.beverage_id AND b.caffeine_mg_per_serving > 0)
         ON k.student_id = n.student_id
        AND k.consumed_at > n.window_start
        AND k.consumed_at < n.window_end
  GROUP BY n.student_id, n.checkin_id, n.latency_min
),
per_student AS (
  SELECT student_id, category, COUNT(*) AS nights, AVG(latency_min) AS mean_latency
  FROM classified
  GROUP BY student_id, category
),
paired AS (                -- students with both categories, and their within-student difference
  SELECT l.student_id, l.mean_latency - e.mean_latency AS diff_min
  FROM per_student l
  JOIN per_student e ON e.student_id = l.student_id AND e.category = 'earlier'
  WHERE l.category = 'late'
)
SELECT c.label                                      AS caffeine_night,
       COUNT(p.student_id)                          AS n_students,
       CAST(COALESCE(SUM(p.nights), 0) AS SIGNED)   AS n_nights,
       ROUND(AVG(p.mean_latency), 1)                AS mean_latency_min,
       CASE WHEN c.category = 'late'
            THEN (SELECT ROUND(AVG(diff_min), 1) FROM paired) END AS paired_diff_min
FROM (SELECT 'late' AS category, 'Late caffeine' AS label, 1 AS ord
      UNION ALL SELECT 'earlier', 'Earlier caffeine only', 2
      UNION ALL SELECT 'none', 'No logged caffeine', 3) c
LEFT JOIN per_student p ON p.category = c.category
                       AND p.student_id IN (SELECT student_id FROM paired)
GROUP BY c.category, c.label, c.ord
ORDER BY c.ord;
```

**Parameters used:** @data_source = simulated, @late_after = 14:00:00 (data source: simulated)  
**Units and row labels:** Rows: night category for students with both late and earlier-only nights. Latency in minutes to fall asleep (mean of per-student means); paired_diff_min = mean within-student late - earlier.

**Output** (3 rows):

| caffeine_night | n_students | n_nights | mean_latency_min | paired_diff_min |
|---|---|---|---|---|
| Late caffeine | 100 | 1755 | 26.9 | 10.4 |
| Earlier caffeine only | 100 | 2360 | 16.5 |  |
| No logged caffeine | 100 | 2173 | 16.4 |  |

*Across 100 students with both kinds of nights, late-caffeine nights took 10.4 minutes longer to fall asleep on average (26.9 vs 16.5 min).*

**Published finding:** Gardiner et al. 2023 meta-analysis: caffeine lengthened time to fall asleep by 9.1 min and cut total sleep by 45 min; a cup of coffee should come at least 8.8 h before bed.

## Q4 · Assessment load

```sql
-- Q4 · Assessment load
-- Question: In weeks with @heavy_min or more assessments, do students sleep less and report more stress and
--   exam worry than in lighter weeks?
-- Research: Zunhammer et al. 2014 (150 students): during an exam period students spent about 0.5 h less in
--   bed and perceived stress (PSQ-20) rose from 34 to 54 of 100.
-- Unit: one student-week (Monday-Sunday) with at least one morning diary. The load is the number of distinct
--   assessments (any type) in the student's enrolled sections that start that week, including zero.
-- Morning diaries, evening diaries and assessments are aggregated separately and then joined, so the number of
--   diaries never multiplies the assessment count. Weeks without evening diaries have unknown stress/worry.
-- Output: one row per week type; each column is the mean over student-weeks of that week's mean.
-- Run in MySQL Workbench as-is: the SET lines are the parameters (the Insights page overrides them).

SET @data_source = 'simulated';  -- 'simulated' or 'pilot'
SET @heavy_min = 2;              -- a week with at least this many assessments is heavy

WITH morning_week AS (
  SELECT n.student_id, n.log_date - INTERVAL WEEKDAY(n.log_date) DAY AS week_start,
         AVG(n.sleep_min) AS sleep_min
  FROM v_nightly_sleep n
  WHERE n.data_source = @data_source
  GROUP BY n.student_id, week_start
),
evening_week AS (
  SELECT c.student_id, c.log_date - INTERVAL WEEKDAY(c.log_date) DAY AS week_start,
         AVG(ev.stress) AS stress, AVG(ev.exam_worry) AS worry
  FROM Checkin c
  JOIN Evening_Checkin ev ON ev.checkin_id = c.checkin_id
  JOIN Student s          ON s.student_id = c.student_id
  WHERE s.data_source = @data_source
  GROUP BY c.student_id, week_start
),
load_week AS (
  SELECT e.student_id, DATE(a.starts_at) - INTERVAL WEEKDAY(a.starts_at) DAY AS week_start,
         COUNT(DISTINCT a.assessment_id) AS assessments
  FROM Enrollment e
  JOIN Assessment a ON a.section_id = e.section_id
  JOIN Student s    ON s.student_id = e.student_id
  WHERE s.data_source = @data_source
  GROUP BY e.student_id, week_start
),
student_week AS (
  SELECT m.student_id, m.week_start, COALESCE(l.assessments, 0) AS assessments, m.sleep_min, ev.stress, ev.worry
  FROM morning_week m
  LEFT JOIN evening_week ev ON ev.student_id = m.student_id AND ev.week_start = m.week_start
  LEFT JOIN load_week l     ON l.student_id  = m.student_id AND l.week_start  = m.week_start
)
SELECT g.week_type,
       COUNT(DISTINCT w.student_id)  AS n_students,
       COUNT(w.student_id)           AS n_student_weeks,
       ROUND(AVG(w.assessments), 2)  AS mean_assessments,
       ROUND(AVG(w.sleep_min))       AS mean_sleep_min,
       ROUND(AVG(w.stress), 2)       AS mean_stress,
       ROUND(AVG(w.worry), 2)        AS mean_exam_worry
FROM (SELECT CONCAT('Heavy (', @heavy_min, '+ assessments)') AS week_type, 1 AS heavy
      UNION ALL SELECT CONCAT('Lighter (0-', @heavy_min - 1, ')'), 0) g
LEFT JOIN student_week w ON (w.assessments >= @heavy_min) = g.heavy
GROUP BY g.week_type, g.heavy
ORDER BY g.heavy DESC;
```

**Parameters used:** @data_source = simulated, @heavy_min = 2 (data source: simulated)  
**Units and row labels:** Rows: student-week type. Sleep in minutes per logged night; stress and exam worry on 1-5 scales; mean_assessments = distinct assessments per student-week.

**Output** (2 rows):

| week_type | n_students | n_student_weeks | mean_assessments | mean_sleep_min | mean_stress | mean_exam_worry |
|---|---|---|---|---|---|---|
| Heavy (2+ assessments) | 100 | 398 | 2.39 | 432 | 3.71 | 3.45 |
| Lighter (0-1) | 100 | 768 | 0.52 | 471 | 2.51 | 2.05 |

*Heavy weeks (398 student-weeks) averaged 7h 12m of sleep with stress 3.7/5 and worry 3.5/5, versus 7h 51m, 2.5/5 and 2.0/5 in 768 lighter weeks.*

**Published finding:** Zunhammer et al. 2014 (150 students): during an exam period students spent about 0.5 h less in bed and perceived stress (PSQ-20) rose from 34 to 54 of 100.

## Q5 · Bedtime regularity and sleep quality

```sql
-- Q5 · Bedtime regularity and sleep quality
-- Question: In weeks when a student's bedtime varies more from night to night, is their sleep quality lower?
-- Research: Okano et al. 2019: night-to-night variation in sleep went with lower grades (r = -0.36) and, in
--   male students, lower sleep quality (r = -0.51).
-- Each bedtime is converted to minutes since the preceding noon so that 11:55 PM (715) and 12:05 AM (725)
--   are 10 minutes apart. Unit: one student-week (Monday-Sunday, by wake date) with >= @min_nights diaries.
--   Spread = population standard deviation of that week's bedtimes (minutes); quality = mean 1-5 rating.
-- Output: student-weeks split into quartiles of bedtime spread, most regular first.
-- Run in MySQL Workbench as-is: the SET lines are the parameters (the Insights page overrides them).

SET @data_source = 'simulated';  -- 'simulated' or 'pilot'
SET @min_nights = 4;             -- diaries required in a student-week

WITH night AS (
  SELECT n.student_id, n.log_date - INTERVAL WEEKDAY(n.log_date) DAY AS week_start, n.quality,
         TIMESTAMPDIFF(MINUTE, TIMESTAMP(DATE(n.bed_time - INTERVAL 12 HOUR), '12:00:00'), n.bed_time) AS bed_after_noon_min
  FROM v_nightly_sleep n
  WHERE n.data_source = @data_source
),
student_week AS (
  SELECT student_id, week_start, COUNT(*) AS nights,
         STDDEV_POP(bed_after_noon_min) AS bed_sd_min, AVG(quality) AS quality
  FROM night
  GROUP BY student_id, week_start
  HAVING nights >= @min_nights
),
ranked AS (
  SELECT sw.*, NTILE(4) OVER (ORDER BY sw.bed_sd_min, sw.student_id, sw.week_start) AS quartile
  FROM student_week sw
)
SELECT q.label                                              AS spread_quartile,
       COUNT(DISTINCT r.student_id)                         AS n_students,
       COUNT(r.student_id)                                  AS n_student_weeks,
       CONCAT(ROUND(MIN(r.bed_sd_min)), '-', ROUND(MAX(r.bed_sd_min))) AS sd_range_min,
       ROUND(AVG(r.bed_sd_min), 1)                          AS mean_bedtime_sd_min,
       ROUND(AVG(r.quality), 2)                             AS mean_quality
FROM (SELECT 1 AS quartile, '1 (most regular)' AS label UNION ALL SELECT 2, '2'
      UNION ALL SELECT 3, '3' UNION ALL SELECT 4, '4 (least regular)') q
LEFT JOIN ranked r ON r.quartile = q.quartile
GROUP BY q.quartile, q.label
ORDER BY q.quartile;
```

**Parameters used:** @data_source = simulated, @min_nights = 4 (data source: simulated)  
**Units and row labels:** Rows: quartile of weekly bedtime spread (standard deviation, minutes), most regular first. Quality on a 1-5 scale.

**Output** (4 rows):

| spread_quartile | n_students | n_student_weeks | sd_range_min | mean_bedtime_sd_min | mean_quality |
|---|---|---|---|---|---|
| 1 (most regular) | 74 | 289 | 3-25 | 18.2 | 3.89 |
| 2 | 96 | 289 | 25-38 | 31.4 | 3.74 |
| 3 | 94 | 289 | 38-57 | 46.3 | 3.54 |
| 4 (least regular) | 69 | 289 | 57-140 | 78.6 | 3.35 |

*The most regular student-weeks (bedtime SD about 18 min) averaged sleep quality 3.89/5, versus 3.35/5 for the least regular (about 79 min).*

**Published finding:** Okano et al. 2019: night-to-night variation in sleep went with lower grades (r = -0.36) and, in male students, lower sleep quality (r = -0.51).

## Q6 · Repeated short sleep and stress

```sql
-- Q6 · Repeated short sleep and stress
-- Question: In the 7 wake dates starting @window_start, which students had at least @min_dates dates with under
--   6 hours of sleep AND a same-date evening diary rating stress or exam worry at 4/5 or higher?
-- Research: Yap et al. 2022 (98 students, 15 days): each hour of sleep below a student's own average raised
--   next-day stress by 0.11 on a 0-10 scale. Creswell et al. 2023: students averaging under 6 h lost 0.13 GPA.
-- Each date counts once even when both ratings are high. A short night whose same-date evening diary is missing
--   is unknown: it is not a match and is counted in short_nights_evening_missing.
-- Output: one row per listed student; every row (and the single blank row when nobody qualifies) carries
--   students_in_window = students with any morning diary in the window, and students_listed.
-- Run in MySQL Workbench as-is: the SET lines are the parameters (the Insights page overrides them).
-- Default window: Mon 2026-11-09 to Sun 11-15, semester week 10, when second exams fall (19 assessments on the
--   simulated calendar). Of the 12 Monday-start weeks on the simulated data, it lists the most students (4).
--   Most weeks list 0-1 because a match needs three short nights and three high-stress evenings in one week.
--   The earlier default (10-12) listed 1.

SET @data_source = 'simulated';  -- 'simulated' or 'pilot'
SET @window_start = '2026-11-09'; -- first wake date of the 7-day window
SET @short_min = 360;            -- sleep below this many minutes is short
SET @rating_min = 4;             -- stress or exam worry at or above this rating is high
SET @min_dates = 3;              -- matched dates needed to be listed

WITH morning AS (
  SELECT n.student_id, n.log_date, n.sleep_min
  FROM v_nightly_sleep n
  WHERE n.data_source = @data_source
    AND n.log_date BETWEEN @window_start AND @window_start + INTERVAL 6 DAY
),
short_day AS (             -- one row per short wake date, with that date's evening diary if any
  SELECT m.student_id, m.log_date,
         ev.checkin_id IS NOT NULL AS evening_known,
         COALESCE(ev.stress >= @rating_min OR ev.exam_worry >= @rating_min, 0) AS matched
  FROM morning m
  LEFT JOIN (Checkin c JOIN Evening_Checkin ev ON ev.checkin_id = c.checkin_id)
         ON c.student_id = m.student_id AND c.log_date = m.log_date AND c.kind = 'evening'
  WHERE m.sleep_min < @short_min
),
per_student AS (
  SELECT student_id, CAST(SUM(matched) AS SIGNED) AS matched_dates, COUNT(*) AS short_nights,
         CAST(SUM(NOT evening_known) AS SIGNED) AS missing
  FROM short_day
  GROUP BY student_id
),
totals AS (
  SELECT (SELECT COUNT(DISTINCT student_id) FROM morning)                      AS students_in_window,
         (SELECT COUNT(*) FROM per_student WHERE matched_dates >= @min_dates) AS students_listed
)
SELECT s.pseudonym                 AS student,
       s.chronotype,
       p.matched_dates,
       p.short_nights,
       p.missing                   AS short_nights_evening_missing,
       t.students_in_window,
       t.students_listed
FROM totals t
LEFT JOIN (per_student p JOIN Student s ON s.student_id = p.student_id)
       ON p.matched_dates >= @min_dates
ORDER BY p.matched_dates DESC, s.pseudonym;
```

**Parameters used:** @data_source = simulated, @window_start = 2026-11-09, @short_min = 360, @rating_min = 4, @min_dates = 3 (data source: simulated)  
**Units and row labels:** Rows: listed students. Counts are wake dates in the 7-day window; short = under 6 h of sleep; a blank student row means nobody qualified.

**Output** (4 rows):

| student | chronotype | matched_dates | short_nights | short_nights_evening_missing | students_in_window | students_listed |
|---|---|---|---|---|---|---|
| sim049 | neutral | 4 | 6 | 2 | 93 | 4 |
| sim059 | neutral | 4 | 4 | 0 | 93 | 4 |
| sim026 | neutral | 3 | 3 | 0 | 93 | 4 |
| sim047 | night_owl | 3 | 3 | 0 | 93 | 4 |

*4 of 93 students who logged sleep in this window had repeated short nights followed by a high-stress or high-worry evening; short nights without an evening diary count as unknown, not as matches.*

**Published finding:** Yap et al. 2022 (98 students, 15 days): each hour of sleep below a student's own average raised next-day stress by 0.11 on a 0-10 scale. Creswell et al. 2023: students averaging under 6 h lost 0.13 GPA.
