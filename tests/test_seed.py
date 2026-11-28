"""Simulated-semester generator (scripts/seed_simulated.py) against a real, disposable MySQL database.

Builds `rested_test_seed` once, seeds it, checks invariants and planted patterns, then drops it.
Run: .venv/bin/python -m unittest tests.test_seed
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import db  # noqa: E402
from scripts import seed_simulated  # noqa: E402

TEST_DB = "rested_test_seed"


class SeedTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.build(TEST_DB, drop=True)
        cls.conn = db.connect(TEST_DB)
        cls.stats = seed_simulated.seed(cls.conn)

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()
        conn = db.connect("mysql")
        conn.cursor().execute(f"DROP DATABASE IF EXISTS `{TEST_DB}`")
        conn.close()

    def scalar(self, sql):
        cur = self.conn.cursor()
        cur.execute(sql)
        (value,) = cur.fetchone()
        cur.close()
        return value

    def test_students_and_archetypes(self):
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM Student WHERE data_source = 'simulated'"), 100)
        self.assertEqual(dict(self.stats["archetypes"]), {"steady": 35, "crammer": 25, "night_owl": 25, "early": 15})
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM Student WHERE chronotype = 'night_owl'"), 25)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM Student WHERE pseudonym = 'Demo Student'"), 0)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM Course WHERE code = 'DEMO 1000'"), 0)

    def test_four_enrollments_each(self):
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM (SELECT student_id FROM Enrollment"
                                     " GROUP BY student_id HAVING COUNT(*) <> 4) x"), 0)

    def test_missing_rate(self):
        logged = self.scalar("SELECT COUNT(*) FROM Checkin")
        rate = 1 - logged / (100 * len(seed_simulated.DAYS) * 2)
        self.assertAlmostEqual(rate, self.stats["missing_rate"])
        self.assertTrue(0.10 <= rate <= 0.20, rate)

    def test_diaries_valid_and_alerts(self):
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM v_nightly_sleep WHERE sleep_min < 0"), 0)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM v_nightly_sleep WHERE DATE(wake_time) <> log_date"), 0)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM Checkin c LEFT JOIN Morning_Checkin m USING (checkin_id)"
                                     " LEFT JOIN Evening_Checkin e USING (checkin_id)"
                                     " WHERE m.checkin_id IS NULL AND e.checkin_id IS NULL"), 0)
        self.assertGreater(self.scalar("SELECT COUNT(*) FROM Alert"), 0)

    def test_every_enrolled_assessment_scored(self):
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM Enrollment e JOIN Assessment a ON a.section_id = e.section_id"
                                     " LEFT JOIN Assessment_Result r ON r.assessment_id = a.assessment_id"
                                     " AND r.student_id = e.student_id WHERE r.result_id IS NULL"), 0)

    def test_planted_patterns_hold(self):
        for query, what, result, ok in seed_simulated.sanity_checks(self.conn):
            with self.subTest(query=query):
                self.assertTrue(ok, f"{what}: {result}")


if __name__ == "__main__":
    unittest.main()
