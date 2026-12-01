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
