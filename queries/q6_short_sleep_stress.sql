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
