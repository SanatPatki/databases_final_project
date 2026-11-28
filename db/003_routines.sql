-- Stored functions for the bedtime recommendation.
-- CONFIGURABLE PLANNING ASSUMPTIONS (demo convention, not clinical advice):
--   * wake up 60 minutes before the first commitment       -> fn_wake_buffer_min()
--   * night owls start winding down 15 minutes earlier     -> fn_winddown_min()
-- Change the numbers here; db.save_recommendation reads them through these functions.

DROP FUNCTION IF EXISTS fn_wake_buffer_min;
DROP FUNCTION IF EXISTS fn_winddown_min;
DROP FUNCTION IF EXISTS fn_suggest_bedtime;

DELIMITER $$

CREATE FUNCTION fn_wake_buffer_min() RETURNS INT DETERMINISTIC NO SQL
BEGIN
  RETURN 60;
END$$

CREATE FUNCTION fn_winddown_min(p_chronotype VARCHAR(20)) RETURNS INT DETERMINISTIC NO SQL
BEGIN
  RETURN IF(p_chronotype = 'night_owl', 15, 0);
END$$

-- bedtime = commitment - wake buffer - sleep target - wind-down
-- Demo: Wed 10:00 class, 480 min, neutral -> 2026-10-21 01:00; Wed 08:00 exam -> 2026-10-20 23:00.
CREATE FUNCTION fn_suggest_bedtime(p_commitment_at DATETIME, p_target_min INT, p_chronotype VARCHAR(20))
RETURNS DATETIME DETERMINISTIC NO SQL
BEGIN
  RETURN p_commitment_at
         - INTERVAL (fn_wake_buffer_min() + p_target_min + fn_winddown_min(p_chronotype)) MINUTE;
END$$

DELIMITER ;
