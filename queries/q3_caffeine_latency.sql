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
