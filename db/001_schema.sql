-- Rested schema: the 18 tables from the proposal.
-- Apply files in db/ in numeric order (scripts/build_db.py does this; each file also runs in Workbench).
-- Conventions:
--   * Integer surrogate PKs, InnoDB, FKs on every relationship.
--   * All times are the student's LOCAL wall-clock time stored as DATETIME/TIME. No time-zone conversion anywhere.
--   * Durations are whole minutes (*_min). Ratings are 1-5.
--   * Weekdays are ISO numbers: 1 = Monday ... 7 = Sunday (= MySQL WEEKDAY(d) + 1).

-- ---------------------------------------------------------------- people & schedule

CREATE TABLE Student (
  student_id   INT AUTO_INCREMENT PRIMARY KEY,
  pseudonym    VARCHAR(50)  NOT NULL UNIQUE,                 -- never a real name
  dob          DATE         NOT NULL,                        -- age is derived per date (see v_nightly_sleep)
  chronotype   ENUM('early','neutral','night_owl') NOT NULL DEFAULT 'neutral',
  target_min   SMALLINT     NOT NULL DEFAULT 480,            -- nightly sleep target; app validates against Sleep_Guideline
  data_source  ENUM('pilot','simulated') NOT NULL,           -- filter on this before any aggregation
  created_at   DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT chk_student_target CHECK (target_min BETWEEN 240 AND 720)
) ENGINE=InnoDB;

CREATE TABLE Course (
  course_id  INT AUTO_INCREMENT PRIMARY KEY,
  code       VARCHAR(20)  NOT NULL UNIQUE,                   -- e.g. 'CS 3200'
  title      VARCHAR(120) NOT NULL
) ENGINE=InnoDB;

CREATE TABLE Section (
  section_id    INT AUTO_INCREMENT PRIMARY KEY,
  course_id     INT         NOT NULL,
  semester      VARCHAR(20) NOT NULL,                        -- e.g. 'Fall 2026'
  section_code  VARCHAR(10) NOT NULL,                        -- e.g. '01'
  UNIQUE KEY uq_section (course_id, semester, section_code),
  CONSTRAINT fk_section_course FOREIGN KEY (course_id) REFERENCES Course (course_id)
) ENGINE=InnoDB;

-- Relationship table: Student M:N Section.
CREATE TABLE Enrollment (
  enrollment_id INT AUTO_INCREMENT PRIMARY KEY,
  student_id    INT NOT NULL,
  section_id    INT NOT NULL,
  UNIQUE KEY uq_enrollment (student_id, section_id),
  KEY ix_enrollment_section (section_id),
  CONSTRAINT fk_enrollment_student FOREIGN KEY (student_id) REFERENCES Student (student_id),
  CONSTRAINT fk_enrollment_section FOREIGN KEY (section_id) REFERENCES Section (section_id)
) ENGINE=InnoDB;

-- A recurring weekly meeting. It occurs on every `weekday` from first_date to last_date (the semester bounds).
CREATE TABLE Class_Meeting (
  meeting_id  INT AUTO_INCREMENT PRIMARY KEY,
  section_id  INT     NOT NULL,
  weekday     TINYINT NOT NULL,                              -- ISO: 1 = Mon ... 7 = Sun
  start_time  TIME    NOT NULL,                              -- local
  end_time    TIME    NOT NULL,
  first_date  DATE    NOT NULL,
  last_date   DATE    NOT NULL,
  KEY ix_meeting_section (section_id, weekday),
  CONSTRAINT fk_meeting_section FOREIGN KEY (section_id) REFERENCES Section (section_id),
  CONSTRAINT chk_meeting_weekday CHECK (weekday BETWEEN 1 AND 7),
  CONSTRAINT chk_meeting_times   CHECK (end_time > start_time),
  CONSTRAINT chk_meeting_dates   CHECK (last_date >= first_date)
) ENGINE=InnoDB;

CREATE TABLE Assessment (
  assessment_id    INT AUTO_INCREMENT PRIMARY KEY,
  section_id       INT          NOT NULL,
  assessment_type  ENUM('exam','quiz','project','presentation') NOT NULL,
  title            VARCHAR(120) NOT NULL,
  starts_at        DATETIME     NOT NULL,                    -- local
  points_possible  DECIMAL(6,2) NOT NULL,
  KEY ix_assessment_section_start (section_id, starts_at),
  KEY ix_assessment_start (starts_at),
  CONSTRAINT fk_assessment_section FOREIGN KEY (section_id) REFERENCES Section (section_id),
  CONSTRAINT chk_assessment_points CHECK (points_possible > 0)
) ENGINE=InnoDB;

-- Relationship table: Student M:N Assessment. Trigger trg_result_bi checks enrollment and earned <= possible.
CREATE TABLE Assessment_Result (
  result_id      INT AUTO_INCREMENT PRIMARY KEY,
  assessment_id  INT          NOT NULL,
  student_id     INT          NOT NULL,
  points_earned  DECIMAL(6,2) NOT NULL,
  UNIQUE KEY uq_result (assessment_id, student_id),
  KEY ix_result_student (student_id),
  CONSTRAINT fk_result_assessment FOREIGN KEY (assessment_id) REFERENCES Assessment (assessment_id),
  CONSTRAINT fk_result_student    FOREIGN KEY (student_id)    REFERENCES Student (student_id),
  CONSTRAINT chk_result_points CHECK (points_earned >= 0)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------- diaries (specialization)

-- Supertype. One row per student, date and kind, so a student can have one morning AND one evening diary per date.
-- Morning log_date = WAKE date (enforced by trg_morning_bi). Evening log_date = the evening's own date.
-- Insert the parent and its subtype in one transaction (db.insert_morning / db.insert_evening).
CREATE TABLE Checkin (
  checkin_id    INT AUTO_INCREMENT PRIMARY KEY,
  student_id    INT  NOT NULL,
  log_date      DATE NOT NULL,
  kind          ENUM('morning','evening') NOT NULL,
  submitted_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_checkin (student_id, log_date, kind),        -- also the student/date index
  KEY ix_checkin_date (log_date),
  CONSTRAINT fk_checkin_student FOREIGN KEY (student_id) REFERENCES Student (student_id)
) ENGINE=InnoDB;

-- Subtype: last night's sleep. PK is also the FK to Checkin. Read-only once submitted (trg_morning_bu).
CREATE TABLE Morning_Checkin (
  checkin_id   INT      NOT NULL PRIMARY KEY,
  bed_time     DATETIME NOT NULL,                            -- local; usually the previous calendar date
  wake_time    DATETIME NOT NULL,                            -- local; DATE(wake_time) = Checkin.log_date
  latency_min  SMALLINT NOT NULL,                            -- minutes to fall asleep
  awakenings   TINYINT  NOT NULL,
  awake_min    SMALLINT NOT NULL,                            -- minutes awake after falling asleep
  quality      TINYINT  NOT NULL,
  sleepiness   TINYINT  NOT NULL,
  CONSTRAINT fk_morning_checkin FOREIGN KEY (checkin_id) REFERENCES Checkin (checkin_id) ON DELETE CASCADE,
  CONSTRAINT chk_morning_order      CHECK (wake_time > bed_time),
  CONSTRAINT chk_morning_in_bed     CHECK (TIMESTAMPDIFF(MINUTE, bed_time, wake_time) <= 1440),
  CONSTRAINT chk_morning_latency    CHECK (latency_min BETWEEN 0 AND 240),
  CONSTRAINT chk_morning_awakenings CHECK (awakenings BETWEEN 0 AND 30),
  CONSTRAINT chk_morning_awake      CHECK (awake_min BETWEEN 0 AND 720),
  CONSTRAINT chk_morning_sleep      CHECK (TIMESTAMPDIFF(MINUTE, bed_time, wake_time) - latency_min - awake_min >= 0),
  CONSTRAINT chk_morning_quality    CHECK (quality BETWEEN 1 AND 5),
  CONSTRAINT chk_morning_sleepiness CHECK (sleepiness BETWEEN 1 AND 5)
) ENGINE=InnoDB;

-- Subtype: the day that is ending.
CREATE TABLE Evening_Checkin (
  checkin_id      INT      NOT NULL PRIMARY KEY,
  stress          TINYINT  NOT NULL,
  mood            TINYINT  NOT NULL,
  exam_worry      TINYINT  NOT NULL,
  exercise_min    SMALLINT NOT NULL DEFAULT 0,
  nap_min         SMALLINT NOT NULL DEFAULT 0,
  last_meal_time  DATETIME NULL,                             -- local
  CONSTRAINT fk_evening_checkin FOREIGN KEY (checkin_id) REFERENCES Checkin (checkin_id) ON DELETE CASCADE,
  CONSTRAINT chk_evening_stress   CHECK (stress BETWEEN 1 AND 5),
  CONSTRAINT chk_evening_mood     CHECK (mood BETWEEN 1 AND 5),
  CONSTRAINT chk_evening_worry    CHECK (exam_worry BETWEEN 1 AND 5),
  CONSTRAINT chk_evening_exercise CHECK (exercise_min BETWEEN 0 AND 1440),
  CONSTRAINT chk_evening_nap      CHECK (nap_min BETWEEN 0 AND 720)
) ENGINE=InnoDB;

-- Relationship table: Evening_Checkin M:N Section. Trigger trg_study_bi checks the student is enrolled.
CREATE TABLE Study_Log (
  study_id    INT AUTO_INCREMENT PRIMARY KEY,
  checkin_id  INT      NOT NULL,
  section_id  INT      NOT NULL,
  minutes     SMALLINT NOT NULL,
  UNIQUE KEY uq_study (checkin_id, section_id),
  KEY ix_study_section (section_id),
  CONSTRAINT fk_study_evening FOREIGN KEY (checkin_id) REFERENCES Evening_Checkin (checkin_id) ON DELETE CASCADE,
  CONSTRAINT fk_study_section FOREIGN KEY (section_id) REFERENCES Section (section_id),
  CONSTRAINT chk_study_minutes CHECK (minutes BETWEEN 1 AND 1440)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------- caffeine

-- Reference rows from USDA FoodData Central (005_reference_data.sql).
CREATE TABLE Beverage (
  beverage_id              INT AUTO_INCREMENT PRIMARY KEY,
  name                     VARCHAR(60)  NOT NULL UNIQUE,
  serving_desc             VARCHAR(60)  NOT NULL,            -- e.g. '1 cup (8 fl oz)'
  serving_g                DECIMAL(6,1) NOT NULL,            -- FDC gram weight of that serving
  caffeine_mg_per_serving  DECIMAL(6,1) NOT NULL,
  fdc_id                   INT          NULL,                -- FoodData Central food id
  source_url               VARCHAR(255) NOT NULL,
  retrieved_on             DATE         NOT NULL,
  CONSTRAINT chk_beverage_serving  CHECK (serving_g > 0),
  CONSTRAINT chk_beverage_caffeine CHECK (caffeine_mg_per_serving >= 0)
) ENGINE=InnoDB;

-- Relationship table: Student M:N Beverage, one row per drink (several per day allowed).
CREATE TABLE Caffeine_Log (
  caffeine_id  INT AUTO_INCREMENT PRIMARY KEY,
  student_id   INT          NOT NULL,
  beverage_id  INT          NOT NULL,
  consumed_at  DATETIME     NOT NULL,                        -- local
  servings     DECIMAL(4,2) NOT NULL DEFAULT 1,
  KEY ix_caffeine_student_time (student_id, consumed_at),
  KEY ix_caffeine_beverage (beverage_id),
  CONSTRAINT fk_caffeine_student  FOREIGN KEY (student_id)  REFERENCES Student (student_id),
  CONSTRAINT fk_caffeine_beverage FOREIGN KEY (beverage_id) REFERENCES Beverage (beverage_id),
  CONSTRAINT chk_caffeine_servings CHECK (servings > 0 AND servings <= 10)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------- planning

-- One row per explicit "calculate" click; history is never overwritten.
-- Inputs are copied in so a later profile change does not rewrite history.
CREATE TABLE Bedtime_Recommendation (
  recommendation_id  INT AUTO_INCREMENT PRIMARY KEY,
  student_id         INT      NOT NULL,
  calculated_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,  -- real clock, not the demo clock
  target_night       DATE     NOT NULL,                      -- the evening the bedtime belongs to (demo: 2026-10-20)
  commitment_at      DATETIME NULL,                          -- earliest next-day commitment; NULL = free morning
  wake_at            DATETIME NOT NULL,                      -- commitment - buffer, or the preferred wake on a free morning
  target_min         SMALLINT NOT NULL,
  chronotype         ENUM('early','neutral','night_owl') NOT NULL,
  buffer_min         SMALLINT NOT NULL,                      -- wake-to-commitment buffer in force (unused on a free morning)
  winddown_min       SMALLINT NOT NULL,                      -- extra wind-down applied (night owls)
  suggested_bedtime  DATETIME NOT NULL,
  KEY ix_recommendation_student (student_id, target_night),
  CONSTRAINT fk_recommendation_student FOREIGN KEY (student_id) REFERENCES Student (student_id),
  CONSTRAINT chk_recommendation_order CHECK (suggested_bedtime < wake_at)
) ENGINE=InnoDB;

-- Age bands with supported target bounds. max_minutes NULL = the source states only a minimum.
CREATE TABLE Sleep_Guideline (
  guideline_id  INT AUTO_INCREMENT PRIMARY KEY,
  min_age       TINYINT      NOT NULL,                       -- inclusive, years
  max_age       TINYINT      NOT NULL,                       -- inclusive, years
  min_minutes   SMALLINT     NOT NULL,
  max_minutes   SMALLINT     NULL,
  source_name   VARCHAR(120) NOT NULL,
  source_url    VARCHAR(255) NOT NULL,
  retrieved_on  DATE         NOT NULL,
  CONSTRAINT chk_guideline_ages    CHECK (max_age >= min_age),
  CONSTRAINT chk_guideline_minutes CHECK (min_minutes > 0 AND (max_minutes IS NULL OR max_minutes >= min_minutes))
) ENGINE=InnoDB;

-- ---------------------------------------------------------------- alerts

CREATE TABLE Campus_Resource (
  resource_id   INT AUTO_INCREMENT PRIMARY KEY,
  name          VARCHAR(120) NOT NULL UNIQUE,
  description   VARCHAR(255) NOT NULL,                       -- one supportive line shown with an alert
  url           VARCHAR(255) NOT NULL,
  retrieved_on  DATE         NOT NULL
) ENGINE=InnoDB;

-- A night is "short" when sleep_min < threshold_min. The rule fires when streak_len consecutive wake dates are short.
CREATE TABLE Alert_Rule (
  alert_rule_id  INT AUTO_INCREMENT PRIMARY KEY,
  name           VARCHAR(80) NOT NULL UNIQUE,
  threshold_min  SMALLINT    NOT NULL,
  streak_len     TINYINT     NOT NULL,
  resource_id    INT         NOT NULL,
  is_active      BOOLEAN     NOT NULL DEFAULT TRUE,
  CONSTRAINT fk_rule_resource FOREIGN KEY (resource_id) REFERENCES Campus_Resource (resource_id),
  CONSTRAINT chk_rule_threshold CHECK (threshold_min > 0),
  CONSTRAINT chk_rule_streak    CHECK (streak_len >= 1)
) ENGINE=InnoDB;

-- Written only by trigger trg_morning_ai. wake_date = the wake date that completed the streak.
CREATE TABLE Alert (
  alert_id       INT AUTO_INCREMENT PRIMARY KEY,
  student_id     INT      NOT NULL,
  alert_rule_id  INT      NOT NULL,
  wake_date      DATE     NOT NULL,
  created_at     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_alert (student_id, alert_rule_id, wake_date),
  KEY ix_alert_rule (alert_rule_id),
  CONSTRAINT fk_alert_student FOREIGN KEY (student_id)    REFERENCES Student (student_id),
  CONSTRAINT fk_alert_rule    FOREIGN KEY (alert_rule_id) REFERENCES Alert_Rule (alert_rule_id)
) ENGINE=InnoDB;
