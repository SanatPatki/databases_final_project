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
