-- Views. Depends on 001_schema.sql.

-- One row per morning diary (wake date = log_date).
-- sleep_min = time in bed - minutes to fall asleep - minutes awake overnight.
-- CHECK constraints on Morning_Checkin reject wake <= bed and negative sleep, so sleep_min is never negative here.
-- target_min is the student's CURRENT target (Student has no target history).
-- Filter data_source before aggregating; for a 7-night window sum shortfall_min and count rows (= logged nights of 7).
CREATE OR REPLACE VIEW v_nightly_sleep AS
SELECT c.checkin_id,
       c.student_id,
       s.data_source,
       s.chronotype,
       c.log_date,
       m.bed_time,
       m.wake_time,
       m.latency_min,
       m.awakenings,
       m.awake_min,
       m.quality,
       m.sleepiness,
       TIMESTAMPDIFF(MINUTE, m.bed_time, m.wake_time)                                   AS in_bed_min,
       TIMESTAMPDIFF(MINUTE, m.bed_time, m.wake_time) - m.latency_min - m.awake_min     AS sleep_min,
       s.target_min,
       GREATEST(0, s.target_min
                   - (TIMESTAMPDIFF(MINUTE, m.bed_time, m.wake_time) - m.latency_min - m.awake_min)) AS shortfall_min,
       TIMESTAMPDIFF(YEAR, s.dob, c.log_date)                                           AS age_on_date
FROM Checkin c
JOIN Morning_Checkin m ON m.checkin_id = c.checkin_id
JOIN Student s         ON s.student_id = c.student_id;

-- Every dated commitment of every student: each weekly class occurrence inside its semester bounds,
-- plus every assessment of an enrolled section. kind is 'class' or the assessment_type.
-- Next-day commitment for student S on demo date D (what db.next_commitment runs):
--   SELECT * FROM v_commitment
--   WHERE student_id = S AND commitment_at >= D + INTERVAL 1 DAY AND commitment_at < D + INTERVAL 2 DAY
--   ORDER BY commitment_at LIMIT 1;
-- Meetings expand for at most 53 weeks after first_date.
CREATE OR REPLACE VIEW v_commitment AS
WITH RECURSIVE wk (n) AS (SELECT 0 UNION ALL SELECT n + 1 FROM wk WHERE n < 52)
SELECT e.student_id,
       TIMESTAMP(cm.first_date + INTERVAL (MOD(cm.weekday - 1 - WEEKDAY(cm.first_date) + 7, 7) + 7 * wk.n) DAY,
                 cm.start_time)         AS commitment_at,
       'class'                          AS kind,
       cm.section_id,
       co.code                          AS course_code,
       CONCAT(co.code, ' class')        AS label
FROM Enrollment e
JOIN Class_Meeting cm ON cm.section_id = e.section_id
JOIN Section se       ON se.section_id = cm.section_id
JOIN Course co        ON co.course_id  = se.course_id
JOIN wk               ON cm.first_date + INTERVAL (MOD(cm.weekday - 1 - WEEKDAY(cm.first_date) + 7, 7) + 7 * wk.n) DAY
                         <= cm.last_date
UNION ALL
SELECT e.student_id,
       a.starts_at,
       a.assessment_type,
       a.section_id,
       co.code,
       CONCAT(co.code, ' ', a.title)
FROM Enrollment e
JOIN Assessment a ON a.section_id  = e.section_id
JOIN Section se   ON se.section_id = a.section_id
JOIN Course co    ON co.course_id  = se.course_id;
