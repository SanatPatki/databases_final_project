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
