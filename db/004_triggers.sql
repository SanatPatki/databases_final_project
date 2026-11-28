-- Triggers. Depends on 001-003. Errors are raised with SQLSTATE '45000' and a readable message.

DROP TRIGGER IF EXISTS trg_morning_bi;
DROP TRIGGER IF EXISTS trg_morning_bu;
DROP TRIGGER IF EXISTS trg_morning_ai;
DROP TRIGGER IF EXISTS trg_evening_bi;
DROP TRIGGER IF EXISTS trg_study_bi;
DROP TRIGGER IF EXISTS trg_result_bi;

DELIMITER $$

-- Morning diary integrity (the parent Checkin row is inserted first, in the same transaction):
--   * the parent must be a 'morning' check-in
--   * log_date is the wake date: DATE(wake_time) must equal Checkin.log_date
--   * chronological order per student: reject a log dated on/before the student's latest morning log,
--     so the streak in trg_morning_ai is always computed over complete history. Load seed diaries oldest first.
CREATE TRIGGER trg_morning_bi BEFORE INSERT ON Morning_Checkin FOR EACH ROW
BEGIN
  DECLARE v_student INT;
  DECLARE v_date DATE;
  DECLARE v_kind VARCHAR(10);

  SELECT student_id, log_date, kind INTO v_student, v_date, v_kind
  FROM Checkin WHERE checkin_id = NEW.checkin_id;

  IF v_kind <> 'morning' THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Morning_Checkin must reference a morning Checkin';
  END IF;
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

-- Streak alert. For every active rule: if the new wake date completes exactly streak_len consecutive short
-- wake dates (sleep_min < threshold_min on each of the last streak_len dates, and the date just before that
-- window was NOT short or not logged), insert one Alert. A missing date or a long-enough night breaks the
-- streak; a 4th consecutive short night does not match (the window's preceding date is short) so no new alert.
CREATE TRIGGER trg_morning_ai AFTER INSERT ON Morning_Checkin FOR EACH ROW
BEGIN
  DECLARE v_student INT;
  DECLARE v_date DATE;

  SELECT student_id, log_date INTO v_student, v_date FROM Checkin WHERE checkin_id = NEW.checkin_id;

  INSERT INTO Alert (student_id, alert_rule_id, wake_date)
  SELECT v_student, r.alert_rule_id, v_date
  FROM Alert_Rule r
  WHERE r.is_active
    AND (SELECT COUNT(*) FROM v_nightly_sleep n
         WHERE n.student_id = v_student
           AND n.log_date BETWEEN v_date - INTERVAL (r.streak_len - 1) DAY AND v_date
           AND n.sleep_min < r.threshold_min) = r.streak_len
    AND NOT EXISTS (SELECT 1 FROM v_nightly_sleep n
                    WHERE n.student_id = v_student
                      AND n.log_date = v_date - INTERVAL r.streak_len DAY
                      AND n.sleep_min < r.threshold_min);
END$$

CREATE TRIGGER trg_evening_bi BEFORE INSERT ON Evening_Checkin FOR EACH ROW
BEGIN
  IF (SELECT kind FROM Checkin WHERE checkin_id = NEW.checkin_id) <> 'evening' THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Evening_Checkin must reference an evening Checkin';
  END IF;
END$$

-- Study time may only be logged for a section the student is enrolled in.
CREATE TRIGGER trg_study_bi BEFORE INSERT ON Study_Log FOR EACH ROW
BEGIN
  IF NOT EXISTS (SELECT 1 FROM Checkin c JOIN Enrollment e ON e.student_id = c.student_id
                 WHERE c.checkin_id = NEW.checkin_id AND e.section_id = NEW.section_id) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Study_Log section must be one the student is enrolled in';
  END IF;
END$$

-- A result needs an enrollment in the assessment's section and points_earned <= points_possible.
CREATE TRIGGER trg_result_bi BEFORE INSERT ON Assessment_Result FOR EACH ROW
BEGIN
  DECLARE v_section INT;
  DECLARE v_possible DECIMAL(6,2);

  SELECT section_id, points_possible INTO v_section, v_possible
  FROM Assessment WHERE assessment_id = NEW.assessment_id;

  IF NOT EXISTS (SELECT 1 FROM Enrollment WHERE student_id = NEW.student_id AND section_id = v_section) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Assessment_Result student is not enrolled in the section';
  END IF;
  IF NEW.points_earned > v_possible THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'points_earned exceeds points_possible';
  END IF;
END$$

DELIMITER ;
