"""Semester setup write paths (db.create_student, db.add_class) against a real MySQL database.

Each test rebuilds the disposable database `rested_test_setup` (never rested or rested_demo) and loads the demo
fixture, whose DEMO 1000 / Fall 2026 / 01 section is the existing shared section. Run:
.venv/bin/python -m unittest discover tests
"""
import sys
import unittest
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import mysql.connector  # noqa: E402

import db  # noqa: E402
from scripts import demo_fixture  # noqa: E402

TEST_DB = "rested_test_setup"
FALL = ("Fall 2026", date(2026, 9, 8), date(2026, 12, 10))  # semester, first_date, last_date


class SemesterSetupTest(unittest.TestCase):
    @classmethod
    def tearDownClass(cls):
        conn = db.connect("mysql")
        conn.cursor().execute(f"DROP DATABASE IF EXISTS `{TEST_DB}`")
        conn.close()

    def setUp(self):
        db.build(TEST_DB, drop=True)
        self.conn = db.connect(TEST_DB)
        self.demo_id, self.demo_section = demo_fixture.load(self.conn)
        self.student_id = db.create_student(self.conn, "Avery", date(2005, 5, 5), "night_owl", 450)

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
        return tuple(self.scalar(f"SELECT COUNT(*) FROM {t}") for t in ("Course", "Section", "Class_Meeting", "Enrollment"))

    def add(self, code="CS 3200", section_code="01", weekdays=(2, 5), start="09:50", end="11:30", semester=FALL):
        name, first, last = semester
        return db.add_class(self.conn, self.student_id, code, "Database Design", name, section_code, weekdays,
                            start, end, first, last)

    def test_create_student_is_pilot(self):
        self.assertEqual(self.scalar("SELECT CONCAT_WS(',', pseudonym, dob, chronotype, target_min, data_source)"
                                     " FROM Student WHERE student_id = %s", (self.student_id,)),
                         "Avery,2005-05-05,night_owl,450,pilot")

    def test_duplicate_pseudonym_raises_and_keeps_nothing(self):
        with self.assertRaises(mysql.connector.IntegrityError):
            db.create_student(self.conn, "Avery", date(2004, 1, 1), "early", 480)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM Student WHERE pseudonym = 'Avery'"), 1)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM Student"), 2)

    def test_new_class_creates_course_section_meetings_enrollment(self):
        before = self.counts()
        section_id, created = self.add()
        self.assertTrue(created)
        self.assertEqual(tuple(n - b for n, b in zip(self.counts(), before)), (1, 1, 2, 1))
        self.assertEqual(self.scalar("SELECT GROUP_CONCAT(weekday ORDER BY weekday) FROM Class_Meeting"
                                     " WHERE section_id = %s", (section_id,)), "2,5")
        nxt = db.next_commitment(self.conn, self.student_id, date(2026, 10, 19))  # Monday -> Tuesday class
        self.assertEqual((nxt["commitment_at"], nxt["section_id"], nxt["label"]),
                         (datetime(2026, 10, 20, 9, 50), section_id, "CS 3200 class"))
        self.assertIsNone(db.next_commitment(self.conn, self.student_id, date(2026, 10, 20)))  # Wednesday is free

    def test_another_section_of_an_existing_course_reuses_the_course(self):
        first, _ = self.add()
        second, created = self.add(section_code="02", weekdays=(1,))
        self.assertTrue(created)
        self.assertNotEqual(first, second)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM Course WHERE code = 'CS 3200'"), 1)

    def test_existing_section_enrolls_without_new_meetings(self):
        before = self.counts()
        section_id, created = db.add_class(self.conn, self.student_id, demo_fixture.COURSE_CODE, "Ignored title",
                                           "Fall 2026", "01", (1, 2, 3), "07:00", "08:00", *FALL[1:])
        self.assertEqual((section_id, created), (self.demo_section, False))
        self.assertEqual(tuple(n - b for n, b in zip(self.counts(), before)), (0, 0, 0, 1))
        nxt = db.next_commitment(self.conn, self.student_id, date(2026, 10, 20))  # inherits the Wednesday 10:00 class
        self.assertEqual((nxt["commitment_at"], nxt["section_id"]), (datetime(2026, 10, 21, 10, 0), self.demo_section))

    def test_failure_partway_rolls_back_everything(self):
        before = self.counts()
        with self.assertRaises(mysql.connector.Error):  # chk_meeting_times on the first Class_Meeting row
            self.add(start="11:30", end="09:50")
        with self.assertRaises(mysql.connector.Error):  # chk_meeting_weekday on the second row
            self.add(weekdays=(2, 8))
        self.assertEqual(self.counts(), before)
        self.add()  # the same class goes in once the input is fixed
        with self.assertRaises(mysql.connector.IntegrityError):  # already enrolled
            self.add()
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM Enrollment WHERE student_id = %s", (self.student_id,)), 1)


if __name__ == "__main__":
    unittest.main()
