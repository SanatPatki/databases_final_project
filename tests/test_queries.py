"""Q1-Q6 (queries/*.sql via analytics.run) against small hand-calculated fixtures in a real MySQL database.

Each test rebuilds the disposable database `rested_test_queries` and loads its fixture twice: once as simulated
and once as an identical pilot copy. Expected numbers are for one data source, so any pilot row leaking into a
simulated result changes the counts. Run: .venv/bin/python -m unittest discover tests
"""
import sys
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import analytics  # noqa: E402
import db  # noqa: E402

TEST_DB = "rested_test_queries"
SOURCES = ("simulated", "pilot")


def d(month, day):
    return date(2026, month, day)


def t(month, day, hour, minute=0):
    return datetime(2026, month, day, hour, minute)


class Fixture:
    """Tiny insert helpers. Names are prefixed with the data source so pilot and simulated rows never collide."""

    def __init__(self, conn, source):
        self.conn, self.source, self.cur = conn, source, conn.cursor()

    def _insert(self, sql, params):
        self.cur.execute(sql, params)
        self.conn.commit()
        return self.cur.lastrowid

    def student(self, name, chronotype="neutral", target=480):
        return self._insert("INSERT INTO Student (pseudonym, dob, chronotype, target_min, data_source)"
                            " VALUES (%s, '2005-01-01', %s, %s, %s)",
                            (f"{self.source[:3]}-{name}", chronotype, target, self.source))

    def section(self, code, meeting_start=None, first=d(9, 1), last=d(12, 15)):
        course = self._insert("INSERT INTO Course (code, title) VALUES (%s, %s)", (f"{self.source[:3]} {code}", code))
        section = self._insert("INSERT INTO Section (course_id, semester, section_code) VALUES (%s, 'Fall 2026', '01')",
                               (course,))
        if meeting_start:
            self._insert("INSERT INTO Class_Meeting (section_id, weekday, start_time, end_time, first_date, last_date)"
                         " VALUES (%s, 1, %s, '23:00', %s, %s)", (section, meeting_start, first, last))
        return section

    def enroll(self, student, *sections):
        for section in sections:
            self._insert("INSERT INTO Enrollment (student_id, section_id) VALUES (%s, %s)", (student, section))

    def assessment(self, section, starts_at, kind="exam"):
        return self._insert("INSERT INTO Assessment (section_id, assessment_type, title, starts_at, points_possible)"
                            " VALUES (%s, %s, 'A', %s, 100)", (section, kind, starts_at))

    def result(self, assessment, student, earned):
        self._insert("INSERT INTO Assessment_Result (assessment_id, student_id, points_earned) VALUES (%s, %s, %s)",
                     (assessment, student, earned))

    def drink(self, student, at):
        self._insert("INSERT INTO Caffeine_Log (student_id, beverage_id, consumed_at)"
                     " SELECT %s, beverage_id, %s FROM Beverage WHERE name = 'Brewed coffee'", (student, at))

    def night(self, student, wake_date, sleep_min=None, bed=None, latency=0, quality=3, wake_hour=7):
        """Morning diary; give sleep_min (bed = wake - sleep - latency) or an explicit bed time."""
        wake = datetime.combine(wake_date, datetime.min.time()) + timedelta(hours=wake_hour)
        bed = bed or wake - timedelta(minutes=sleep_min + latency)
        db.insert_morning(self.conn, student, wake_date, bed, wake, latency, 0, 0, quality, 3)

    def evening(self, student, log_date, stress, worry):
        db.insert_evening(self.conn, student, log_date, stress, 3, worry)


class QueryTest(unittest.TestCase):
    @classmethod
    def tearDownClass(cls):
        conn = db.connect("mysql")
        conn.cursor().execute(f"DROP DATABASE IF EXISTS `{TEST_DB}`")
        conn.close()

    def setUp(self):
        db.build(TEST_DB, drop=True)
        self.conn = db.connect(TEST_DB)

    def tearDown(self):
        self.conn.close()

    def load(self, fixture):
        for source in SOURCES:
            fixture(Fixture(self.conn, source))

    def rows(self, qid, **params):
        df = analytics.run(self.conn, qid, **params)
        return [tuple(None if v != v else v for v in row) for row in df.itertuples(index=False)]  # NaN -> None

    # ------------------------------------------------------------ Q1
    @staticmethod
    def q1_fixture(f):
        sec = f.section("Q1")
        a, b = f.student("A"), f.student("B")
        f.enroll(a, sec)
        f.enroll(b, sec)
        e1, e2, e3 = (f.assessment(sec, t(10, day, 10)) for day in (7, 14, 21))
        quiz = f.assessment(sec, t(10, 14, 9), kind="quiz")  # same window as e2; not an exam, must be ignored
        # A, exam 1 window: 480 x3 then 300 on exam morning -> mean 435, morning 300. Score 60.
        for day, sleep in [(4, 480), (5, 480), (6, 480), (7, 300),
                           # exam 2 window: 300 x3 then 480 on exam morning -> mean 345, morning 480. Score 90.
                           (11, 300), (12, 300), (13, 300), (14, 480),
                           # exam 3: only 3 nights and no exam-morning diary -> ineligible. Score 30.
                           (18, 480), (19, 480), (20, 480)]:
            f.night(a, d(10, day), sleep)
        for exam, score in [(e1, 60), (e2, 90), (e3, 30), (quiz, 0)]:
            f.result(exam, a, score)
        # B: exam 1 eligible, exam 2 has only the exam-morning night -> one eligible exam -> B excluded.
        for day in (4, 5, 6, 7, 14):
            f.night(b, d(10, day), 300)
        f.result(e1, b, 50)
        f.result(e2, b, 100)

    def test_q1_pre_exam_sleep(self):
        self.load(self.q1_fixture)
        # devs: exam1 -15, exam2 +15. Week measure x = 7.25 h, 5.75 h -> slope 30 / -1.5 = -20.
        # Morning x = 5 h, 8 h -> slope 30 / 3 = +10.
        self.assertEqual(self.rows("q1"), [
            ("7-night mean", 1, 2, 6.5, 1, 15.0, -15.0, -20.0),
            ("Exam morning", 1, 2, 6.5, 1, -15.0, 15.0, 10.0),
        ])

    # ------------------------------------------------------------ Q2
    @staticmethod
    def q2_fixture(f):
        early, late = f.section("EARLY", "08:00"), f.section("LATE", "10:00")
        ended = f.section("OLD", "07:30", last=d(10, 1))  # early meeting, but the semester bounds end before the week
        people = [  # name, chronotype, sections, (first wake day in October, nights, sleep_min)
            ("O1", "night_owl", [early], [(12, 5, 400)]),          # owl+early, below
            ("O2", "night_owl", [early, late], [(12, 4, 500)]),    # owl+early, not below
            ("O3", "night_owl", [early], [(12, 3, 300)]),          # only 3 nights -> not eligible
            ("N1", "neutral", [early], [(12, 4, 470)]),            # other, below
            ("N2", "night_owl", [late], [(12, 4, 490)]),           # owl without early class -> other
            ("N3", "neutral", [late], [(5, 4, 300), (12, 4, 480)]),  # earlier week ignored; 480 = target, not below
            ("N4", "neutral", [late], [(13, 4, 490)]),
            ("O4", "night_owl", [ended], [(12, 4, 400)]),          # meeting ended -> other, below
        ]
        for name, chronotype, sections, runs in people:
            sid = f.student(name, chronotype)
            f.enroll(sid, *sections)
            for start, count, sleep in runs:
                for day in range(start, start + count):
                    f.night(sid, d(10, day), sleep)

    def test_q2_below_target(self):
        self.load(self.q2_fixture)
        self.assertEqual(self.rows("q2"), [
            ("Night owl with pre-9 AM class", 2, 1, 50.0, 450.0, "sim-O1"),
            ("All other students", 5, 2, 40.0, 466.0, "sim-N1, sim-O4"),
        ])
        self.assertEqual(self.rows("q2", data_source="pilot")[1][-1], "pil-N1, pil-O4")

    # ------------------------------------------------------------ Q3
    @staticmethod
    def q3_fixture(f):
        c, dd, e = f.student("C"), f.student("D"), f.student("E")
        # C: wake 07:00 daily, bed 23:00 the previous evening unless given. Drink windows run prev wake -> bed.
        f.drink(c, t(9, 30, 20))                         # before the first diary: no previous wake, night skipped
        f.night(c, d(10, 1), 480, latency=90)
        f.drink(c, t(10, 1, 9))
        f.night(c, d(10, 2), 470, latency=10)            # earlier only
        f.drink(c, t(10, 2, 15))
        f.night(c, d(10, 3), 450, latency=30)            # late (3 PM)
        f.drink(c, t(10, 3, 8))
        f.drink(c, t(10, 4, 0, 30))                      # after midnight, before the 01:00 bedtime
        f.night(c, d(10, 4), bed=t(10, 4, 1), latency=40)  # late: belongs to this night, not the next
        f.night(c, d(10, 5), 475, latency=5)             # no drinks
        f.drink(c, t(10, 5, 13, 59))
        f.drink(c, t(10, 6, 6))                          # while asleep: in no window
        f.night(c, d(10, 6), 460, latency=20)            # earlier only
        f.night(c, d(10, 7), 465, latency=15)            # no drinks (06:00 drink was before this window opened)
        # D: earlier-only nights only -> not paired, excluded everywhere.
        for day in (1, 2, 3):
            f.drink(dd, t(10, day, 9))
            f.night(dd, d(10, day), 400, latency=50)
        # E: one late night (60 min) and one earlier night (20 min).
        f.night(e, d(10, 1), 480)
        f.drink(e, t(10, 1, 21))
        f.night(e, d(10, 2), 400, latency=60)
        f.drink(e, t(10, 2, 10))
        f.night(e, d(10, 3), 440, latency=20)

    def test_q3_caffeine_latency(self):
        self.load(self.q3_fixture)
        # C: late (30, 40) = 35, earlier (10, 20) = 15, none (5, 15) = 10 -> diff 20. E: late 60, earlier 20 -> 40.
        self.assertEqual(self.rows("q3"), [
            ("Late caffeine", 2, 3, 47.5, 30.0),
            ("Earlier caffeine only", 2, 3, 17.5, None),
            ("No logged caffeine", 1, 2, 10.0, None),
        ])

    # ------------------------------------------------------------ Q4
    @staticmethod
    def q4_fixture(f):
        s1, s2, other = f.section("S1"), f.section("S2"), f.section("NOT ENROLLED")
        fs, g = f.student("F"), f.student("G")
        f.enroll(fs, s1, s2)
        f.enroll(g, s1)
        f.assessment(s1, t(10, 13, 9))                   # week of 10-12: S1 exam ...
        f.assessment(s2, t(10, 15, 10), kind="quiz")    # ... and S2 quiz -> F has 2, G has 1
        f.assessment(other, t(10, 20, 9))                # nobody enrolled
        f.assessment(s1, t(10, 28, 9), kind="project")   # week of 10-26: 1
        f.assessment(s1, t(11, 3, 9))                    # week without diaries: no student-week row
        for day in range(12, 17):                        # F heavy week: five mornings and five evenings
            f.night(fs, d(10, day), 360)
            f.evening(fs, d(10, day), 4, 5)
        for day in (19, 20, 21):                         # F zero-assessment week
            f.night(fs, d(10, day), 480)
        f.evening(fs, d(10, 19), 2, 1)
        f.evening(fs, d(10, 20), 2, 1)
        f.night(fs, d(10, 26), 420)                      # F one-assessment week, no evenings
        f.night(fs, d(10, 27), 420)
        f.night(g, d(10, 13), 300)                       # G one-assessment week
        f.evening(g, d(10, 13), 3, 3)

    def test_q4_assessment_load(self):
        self.load(self.q4_fixture)
        self.assertEqual(self.rows("q4"), [
            ("Heavy (2+ assessments)", 1, 1, 2.0, 360.0, 4.0, 5.0),  # 2 assessments despite 5+5 diaries
            ("Lighter (0-1)", 2, 3, 0.67, 400.0, 2.5, 2.0),
        ])

    # ------------------------------------------------------------ Q5
    @staticmethod
    def q5_fixture(f):
        h, i = f.student("H"), f.student("I")
        # H, week of 10-12: 11:55 PM / 12:05 AM alternating = 715 / 725 min after noon -> SD 5. Quality 4.
        for wake_day, bed in [(13, t(10, 12, 23, 55)), (14, t(10, 14, 0, 5)),
                              (15, t(10, 14, 23, 55)), (16, t(10, 16, 0, 5))]:
            f.night(h, d(10, wake_day), bed=bed, quality=4)
        # H, week of 10-19: 10 PM / 2 AM alternating = 600 / 840 -> SD 120. Quality 2.
        for wake_day, bed in [(20, t(10, 19, 22)), (21, t(10, 21, 2)), (22, t(10, 21, 22)), (23, t(10, 23, 2))]:
            f.night(h, d(10, wake_day), bed=bed, quality=2, wake_hour=8)
        for wake_day in (27, 28, 29):                    # only 3 nights -> not a student-week
            f.night(h, d(10, wake_day), 480, quality=1)
        # I, week of 10-12: 11 PM, 11:30 PM, midnight, 12:30 AM = 660..750 -> SD sqrt(1125) = 33.5. Quality 3.
        for wake_day, bed in [(13, t(10, 12, 23)), (14, t(10, 13, 23, 30)), (15, t(10, 15, 0)), (16, t(10, 16, 0, 30))]:
            f.night(i, d(10, wake_day), bed=bed, quality=3)

    def test_q5_bedtime_regularity(self):
        self.load(self.q5_fixture)
        self.assertEqual(self.rows("q5"), [
            ("1 (most regular)", 1, 1, "5-5", 5.0, 4.0),   # 11:55 PM vs 12:05 AM are 10 minutes apart
            ("2", 1, 1, "34-34", 33.5, 3.0),
            ("3", 1, 1, "120-120", 120.0, 2.0),
            ("4 (least regular)", 0, 0, None, None, None),
        ])

    # ------------------------------------------------------------ Q6
    @staticmethod
    def q6_fixture(f):
        j, k, m = f.student("J"), f.student("K"), f.student("L")
        f.night(j, d(10, 11), 300)                       # short + stressed, but before the window
        f.evening(j, d(10, 11), 5, 5)
        for day in range(12, 17):
            f.night(j, d(10, day), 300)
        f.night(j, d(10, 17), 480)                       # long night with a stressed evening: not a match
        for day, stress, worry in [(12, 5, 5),           # both high -> counted once
                                   (13, 4, 1), (14, 1, 4),
                                   (16, 2, 2), (17, 5, 5)]:  # 10-15 evening missing -> unknown
            f.evening(j, d(10, day), stress, worry)
        for day in (12, 13, 14):
            f.night(k, d(10, day), 300)
        f.evening(k, d(10, 12), 5, 5)
        f.evening(k, d(10, 13), 5, 5)                    # 10-14 evening missing -> K has only 2 matches
        f.night(m, d(10, 15), 480)

    def test_q6_short_sleep_stress(self):
        self.load(self.q6_fixture)
        self.assertEqual(self.rows("q6", window_start=d(10, 12)), [("sim-J", "neutral", 3, 5, 1, 3, 1)])
        self.assertEqual(self.rows("q6", window_start=d(10, 12), min_dates=2),
                         [("sim-J", "neutral", 3, 5, 1, 3, 2), ("sim-K", "neutral", 2, 3, 1, 3, 2)])
        self.assertEqual(self.rows("q6", window_start=d(11, 2)), [(None, None, None, None, None, 0, 0)])

    # ------------------------------------------------------------ data source isolation and empty results
    def test_pilot_rows_never_in_simulated_results(self):
        pilot = Fixture(self.conn, "pilot")
        for fixture in (self.q1_fixture, self.q2_fixture, self.q3_fixture, self.q4_fixture, self.q5_fixture,
                        self.q6_fixture):
            fixture(pilot)
        for qid, spec in analytics.QUERIES.items():
            n_col = spec["chart"]["n"] if qid != "q6" else "students_in_window"
            window = {"window_start": d(10, 12)} if qid == "q6" else {}  # the fixtures' week
            sim = analytics.run(self.conn, qid, **window)
            self.assertTrue((sim[n_col].fillna(0) == 0).all(), qid)
            self.assertEqual(analytics.interpret(qid, sim, "simulated"),
                             "No eligible observations for simulated data yet.")
            self.assertGreater(analytics.run(self.conn, qid, data_source="pilot", **window)[n_col].fillna(0).sum(), 0, qid)

    def test_question_and_parameter_help_parsed_from_sql(self):
        q2 = analytics.QUERIES["q2"]
        self.assertTrue(q2["question"].startswith("In the Monday-Sunday week starting @week_start, which students'"))
        self.assertTrue(q2["question"].endswith("than among all other students?"))  # continuation lines joined
        self.assertNotIn("--", q2["question"])
        self.assertNotIn("Eligible student", q2["question"])                   # stops at the next comment block
        self.assertEqual(analytics.QUERIES["q3"]["param_help"]["late_after"],
                         "caffeine after this time on the waking day is late")
        for qid, spec in analytics.QUERIES.items():
            self.assertTrue(spec["question"], qid)
            self.assertEqual(set(spec["param_help"]), set(spec["params"]), qid)  # every parameter has help text

    def test_interpretations(self):
        self.load(self.q3_fixture)
        df = analytics.run(self.conn, "q3")
        self.assertEqual(analytics.interpret("q3", df),
                         "Across 2 students with both kinds of nights, late-caffeine nights took 30.0 minutes longer "
                         "to fall asleep on average (47.5 vs 17.5 min).")
        with self.assertRaises(ValueError):
            analytics.run(self.conn, "q3", nope=1)


if __name__ == "__main__":
    unittest.main()
