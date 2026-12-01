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
