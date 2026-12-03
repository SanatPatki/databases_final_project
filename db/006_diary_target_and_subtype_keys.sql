-- Two design fixes. Depends on 001-005.
-- 1. Each morning diary keeps the sleep target in force when it was logged (Morning_Checkin.target_min), so a
--    later target change no longer rewrites past shortfall. trg_morning_bi copies it from Student on insert.
-- 2. Each subtype row carries its kind and references Checkin (checkin_id, kind), so a Morning_Checkin can only
--    point at a morning Checkin and an Evening_Checkin at an evening one. This replaces the trigger checks.

DROP TRIGGER IF EXISTS trg_morning_bi;
DROP TRIGGER IF EXISTS trg_morning_bu;
DROP TRIGGER IF EXISTS trg_evening_bi;

-- ---------------------------------------------------------------- 1. target at logging time

ALTER TABLE Morning_Checkin
  ADD COLUMN target_min SMALLINT NOT NULL DEFAULT 0 AFTER sleepiness;

UPDATE Morning_Checkin m
JOIN Checkin c ON c.checkin_id = m.checkin_id
JOIN Student s ON s.student_id = c.student_id
SET m.target_min = s.target_min;

ALTER TABLE Morning_Checkin
  ADD CONSTRAINT chk_morning_target CHECK (target_min BETWEEN 240 AND 720);

-- ---------------------------------------------------------------- 2. subtype keys

ALTER TABLE Checkin ADD UNIQUE KEY uq_checkin_kind (checkin_id, kind);

ALTER TABLE Morning_Checkin DROP FOREIGN KEY fk_morning_checkin;
ALTER TABLE Morning_Checkin
  ADD COLUMN kind ENUM('morning','evening') AS ('morning') STORED AFTER checkin_id,
  ADD CONSTRAINT fk_morning_checkin FOREIGN KEY (checkin_id, kind)
    REFERENCES Checkin (checkin_id, kind) ON DELETE CASCADE;

ALTER TABLE Evening_Checkin DROP FOREIGN KEY fk_evening_checkin;
ALTER TABLE Evening_Checkin
  ADD COLUMN kind ENUM('morning','evening') AS ('evening') STORED AFTER checkin_id,
  ADD CONSTRAINT fk_evening_checkin FOREIGN KEY (checkin_id, kind)
    REFERENCES Checkin (checkin_id, kind) ON DELETE CASCADE;

-- ---------------------------------------------------------------- view and triggers

-- Same as 002 except target_min and shortfall_min come from the diary, not the student's current target.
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
       m.target_min,
       GREATEST(0, m.target_min
                   - (TIMESTAMPDIFF(MINUTE, m.bed_time, m.wake_time) - m.latency_min - m.awake_min)) AS shortfall_min,
       TIMESTAMPDIFF(YEAR, s.dob, c.log_date)                                           AS age_on_date
FROM Checkin c
JOIN Morning_Checkin m ON m.checkin_id = c.checkin_id
JOIN Student s         ON s.student_id = c.student_id;

DELIMITER $$

-- Morning diary integrity (the parent Checkin row is inserted first, in the same transaction):
--   * log_date is the wake date: DATE(wake_time) must equal Checkin.log_date
--   * chronological order per student: reject a log dated on/before the student's latest morning log,
--     so the streak in trg_morning_ai is always computed over complete history. Load seed diaries oldest first.
--   * target_min is copied from the student's current target.
-- fk_morning_checkin checks the parent is a morning check-in.
CREATE TRIGGER trg_morning_bi BEFORE INSERT ON Morning_Checkin FOR EACH ROW
BEGIN
  DECLARE v_student INT;
  DECLARE v_date DATE;
  DECLARE v_target SMALLINT;

  SELECT c.student_id, c.log_date, s.target_min INTO v_student, v_date, v_target
  FROM Checkin c JOIN Student s ON s.student_id = c.student_id
  WHERE c.checkin_id = NEW.checkin_id;
  SET NEW.target_min = v_target;

  IF DATE(NEW.wake_time) <> v_date THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Morning log_date must equal the wake date';
  END IF;
  IF EXISTS (SELECT 1 FROM Checkin c JOIN Morning_Checkin m ON m.checkin_id = c.checkin_id
             WHERE c.student_id = v_student AND c.log_date >= v_date) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Morning logs must be entered in date order';
  END IF;
END$$

-- Submitted morning diaries are read-only.
CREATE TRIGGER trg_morning_bu BEFORE UPDATE ON Morning_Checkin FOR EACH ROW
BEGIN
  SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Morning diaries are read-only once submitted';
END$$

DELIMITER ;
