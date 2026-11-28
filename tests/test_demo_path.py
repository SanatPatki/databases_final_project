"""The four demo outcomes from docs/prototype_plan.md, plus input checks, against a real MySQL database.

Each test rebuilds the disposable database `rested_test` (never rested or rested_demo) from db/*.sql
and loads the demo fixture. Run: .venv/bin/python -m unittest discover tests
"""
import sys
import unittest
from datetime import date, datetime, time, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import mysql.connector  # noqa: E402

import db  # noqa: E402
from scripts import demo_fixture  # noqa: E402

TEST_DB = "rested_test"
TUESDAY = date(2026, 10, 20)


def tuesday_diary(conn, student_id):
    # 00:40 -> 06:45 is 365 min in bed; minus 15 latency and 10 awake = 340.
    return db.insert_morning(conn, student_id, TUESDAY, datetime(2026, 10, 20, 0, 40), datetime(2026, 10, 20, 6, 45),
                             15, 1, 10, 2, 4)


def short_night(conn, student_id, wake_date, sleep_min=300):
    wake = datetime.combine(wake_date, time(7, 0))
    return db.insert_morning(conn, student_id, wake_date, wake - timedelta(minutes=sleep_min), wake, 0, 0, 0, 3, 3)


class DemoPathTest(unittest.TestCase):
    @classmethod
    def tearDownClass(cls):
        conn = db.connect("mysql")
        conn.cursor().execute(f"DROP DATABASE IF EXISTS `{TEST_DB}`")
        conn.close()

    def setUp(self):
        db.build(TEST_DB, drop=True)
        self.conn = db.connect(TEST_DB)
        self.student_id, self.section_id = demo_fixture.load(self.conn)

    def tearDown(self):
        self.conn.close()

    def scalar(self, sql, params=()):
        self.conn.commit()  # end any open snapshot so we read the latest committed state
        cur = self.conn.cursor()
        cur.execute(sql, params)
        (value,) = cur.fetchone()
        cur.close()
        return value

    def counts(self):
        return tuple(self.scalar(f"SELECT COUNT(*) FROM {t}") for t in ("Checkin", "Morning_Checkin", "Alert"))

    def alerts(self):
        return self.scalar("SELECT COUNT(*) FROM Alert WHERE student_id = %s", (self.student_id,))

    # (a) Open Today
    def test_today_next_commitment_and_bedtime(self):
        nxt = db.next_commitment(self.conn, self.student_id, TUESDAY)
        self.assertEqual(nxt["commitment_at"], datetime(2026, 10, 21, 10, 0))
        self.assertEqual(nxt["kind"], "class")
        rec = db.save_recommendation(self.conn, self.student_id, TUESDAY, commitment_at=nxt["commitment_at"])
        self.assertEqual(rec["wake_at"], datetime(2026, 10, 21, 9, 0))
        self.assertEqual(rec["suggested_bedtime"], datetime(2026, 10, 21, 1, 0))
        self.assertEqual((rec["buffer_min"], rec["winddown_min"], rec["target_min"]), (60, 0, 480))

    def test_free_morning_and_night_owl(self):
        self.assertIsNone(db.next_commitment(self.conn, self.student_id, date(2026, 10, 21)))  # Thursday is free
        rec = db.save_recommendation(self.conn, self.student_id, date(2026, 10, 21),
                                     preferred_wake=datetime(2026, 10, 22, 9, 30))
        self.assertIsNone(rec["commitment_at"])
        self.assertEqual(rec["suggested_bedtime"], datetime(2026, 10, 22, 1, 30))
        owl = self.scalar("SELECT fn_suggest_bedtime('2026-10-21 10:00', 480, 'night_owl')")
        self.assertEqual(owl, datetime(2026, 10, 21, 0, 45))

    # (b) Enter the Tuesday diary
    def test_tuesday_diary_sleep_and_weekly_shortfall(self):
        checkin_id = tuesday_diary(self.conn, self.student_id)
        self.assertEqual(self.scalar("SELECT sleep_min FROM v_nightly_sleep WHERE checkin_id = %s", (checkin_id,)), 340)
        cur = self.conn.cursor()
        cur.execute("SELECT SUM(shortfall_min), COUNT(*) FROM v_nightly_sleep"
                    " WHERE student_id = %s AND log_date BETWEEN %s - INTERVAL 6 DAY AND %s",
                    (self.student_id, TUESDAY, TUESDAY))
        self.assertEqual(tuple(int(v) for v in cur.fetchone()), (405, 3))  # 6h 45m below target, 3 of 7 nights

    # (c) One alert, linked to the Northeastern resource; duplicates and repeats change nothing
    def test_alert_once_and_duplicate_rejected(self):
        self.assertEqual(self.alerts(), 0)
        tuesday_diary(self.conn, self.student_id)
        cur = self.conn.cursor()
        cur.execute("SELECT a.wake_date, r.name FROM Alert a JOIN Alert_Rule ar ON ar.alert_rule_id = a.alert_rule_id"
                    " JOIN Campus_Resource r ON r.resource_id = ar.resource_id WHERE a.student_id = %s",
                    (self.student_id,))
        self.assertEqual(cur.fetchall(), [(TUESDAY, "Find@Northeastern")])

        before = self.counts()
        with self.assertRaises(mysql.connector.IntegrityError):
            tuesday_diary(self.conn, self.student_id)
        self.assertEqual(self.counts(), before)

        short_night(self.conn, self.student_id, date(2026, 10, 21))  # 4th short night
        self.assertEqual(self.alerts(), 1)

    def test_gap_breaks_streak(self):
        short_night(self.conn, self.student_id, date(2026, 10, 21))  # 10-20 missing
        short_night(self.conn, self.student_id, date(2026, 10, 22))
        self.assertEqual(self.alerts(), 0)
        short_night(self.conn, self.student_id, date(2026, 10, 23))  # 21, 22, 23 is a new streak
        self.assertEqual(self.scalar("SELECT wake_date FROM Alert WHERE student_id = %s", (self.student_id,)),
                         date(2026, 10, 23))

    def test_long_night_breaks_streak(self):
        db.insert_morning(self.conn, self.student_id, TUESDAY, datetime(2026, 10, 19, 23, 0),
                          datetime(2026, 10, 20, 5, 0), 0, 0, 0, 3, 3)  # exactly 360 = not short
        short_night(self.conn, self.student_id, date(2026, 10, 21))
        self.assertEqual(self.alerts(), 0)

    # (d) An 8:00 exam becomes the earliest commitment; history keeps both calculations
    def test_exam_moves_bedtime_and_history_kept(self):
        first = db.save_recommendation(self.conn, self.student_id, TUESDAY,
                                       commitment_at=db.next_commitment(self.conn, self.student_id, TUESDAY)["commitment_at"])
        cur = self.conn.cursor()
        cur.execute("INSERT INTO Assessment (section_id, assessment_type, title, starts_at, points_possible)"
                    " VALUES (%s, 'exam', 'Midterm', %s, 100)", (self.section_id, datetime(2026, 10, 21, 8, 0)))
        self.conn.commit()
        nxt = db.next_commitment(self.conn, self.student_id, TUESDAY)
        self.assertEqual((nxt["commitment_at"], nxt["kind"]), (datetime(2026, 10, 21, 8, 0), "exam"))
        second = db.save_recommendation(self.conn, self.student_id, TUESDAY, commitment_at=nxt["commitment_at"])
        self.assertEqual(second["wake_at"], datetime(2026, 10, 21, 7, 0))
        self.assertEqual(second["suggested_bedtime"], datetime(2026, 10, 20, 23, 0))
        cur.execute("SELECT suggested_bedtime FROM Bedtime_Recommendation WHERE student_id = %s"
                    " AND target_night = %s ORDER BY recommendation_id", (self.student_id, TUESDAY))
        self.assertEqual([r[0] for r in cur.fetchall()], [first["suggested_bedtime"], second["suggested_bedtime"]])

    # Input checks
    def test_bedtime_before_midnight_accepted(self):
        checkin_id = db.insert_morning(self.conn, self.student_id, TUESDAY, datetime(2026, 10, 19, 23, 55),
                                       datetime(2026, 10, 20, 6, 0), 0, 0, 0, 3, 3)
        self.assertEqual(self.scalar("SELECT sleep_min FROM v_nightly_sleep WHERE checkin_id = %s", (checkin_id,)), 365)

    def test_bad_morning_inputs_rejected_and_rolled_back(self):
        before = self.counts()
        bad = [
            (TUESDAY, datetime(2026, 10, 20, 7, 0), datetime(2026, 10, 20, 6, 0), 0, 0, 0),     # wake before bed
            (TUESDAY, datetime(2026, 10, 20, 0, 0), datetime(2026, 10, 20, 1, 0), 50, 1, 20),   # negative sleep
            (TUESDAY, datetime(2026, 10, 20, 23, 0), datetime(2026, 10, 21, 6, 0), 0, 0, 0),    # wake date != log_date
            (date(2026, 10, 17), datetime(2026, 10, 16, 23, 0), datetime(2026, 10, 17, 7, 0), 0, 0, 0),  # out of order
        ]
        for log_date, bed, wake, latency, awakenings, awake in bad:
            with self.subTest(log_date=log_date, bed=bed), self.assertRaises(mysql.connector.Error):
                db.insert_morning(self.conn, self.student_id, log_date, bed, wake, latency, awakenings, awake, 3, 3)
        with self.assertRaises(mysql.connector.Error):  # quality outside 1-5
            db.insert_morning(self.conn, self.student_id, TUESDAY, datetime(2026, 10, 20, 0, 0),
                              datetime(2026, 10, 20, 7, 0), 0, 0, 0, 6, 3)
        self.assertEqual(self.counts(), before)

    def test_evening_rolls_back_when_study_row_fails(self):
        db.insert_evening(self.conn, self.student_id, TUESDAY, 4, 3, 5, 30, 0, datetime(2026, 10, 20, 19, 30),
                          study=[(self.section_id, 90)])
        self.assertEqual(self.scalar("SELECT SUM(minutes) FROM Study_Log"), 90)
        cur = self.conn.cursor()
        cur.execute("INSERT INTO Course (code, title) VALUES ('OTHER 1', 'Not enrolled')")
        cur.execute("INSERT INTO Section (course_id, semester, section_code) VALUES (%s, 'Fall 2026', '01')",
                    (cur.lastrowid,))
        other_section = cur.lastrowid
        self.conn.commit()
        with self.assertRaises(mysql.connector.Error):
            db.insert_evening(self.conn, self.student_id, date(2026, 10, 21), 3, 3, 3,
                              study=[(self.section_id, 30), (other_section, 30)])
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM Checkin WHERE kind = 'evening'"), 1)


if __name__ == "__main__":
    unittest.main()
