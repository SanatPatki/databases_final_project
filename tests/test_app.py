"""The demo walkthrough from docs/prototype_plan.md driven through the Streamlit pages (streamlit.testing AppTest).

Each test rebuilds the disposable database `rested_test_app` (never rested or rested_demo) and loads the demo fixture.
Run: .venv/bin/python -m unittest discover tests
"""
import os
import sys
import unittest
from datetime import date, datetime, time
from pathlib import Path

TEST_DB = "rested_test_app"
os.environ["DB_NAME"] = TEST_DB  # the pages call db.connect(), which reads DB_NAME; set before anything connects

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from streamlit.testing.v1 import AppTest  # noqa: E402

import db  # noqa: E402
from scripts import demo_fixture  # noqa: E402

NEU_URL = "https://healthandwellness.northeastern.edu/findnortheastern/"


def widget(at, kind, label):
    (w,) = [w for w in getattr(at, kind) if w.label == label]
    return w


def click(at, label):
    widget(at, "button", label).click().run()
    assert not at.exception, at.exception


def metrics(at):
    return {m.label: m.value for m in at.metric}


def texts(at, kind):
    return [e.value for e in getattr(at, kind)]


class AppWalkthroughTest(unittest.TestCase):
    @classmethod
    def tearDownClass(cls):
        conn = db.connect("mysql")
        conn.cursor().execute(f"DROP DATABASE IF EXISTS `{TEST_DB}`")
        conn.close()

    def setUp(self):
        db.build(TEST_DB, drop=True)
        conn = db.connect(TEST_DB)
        self.student_id, self.section_id = demo_fixture.load(conn)
        conn.close()

    def scalar(self, sql, params=()):
        conn = db.connect(TEST_DB)
        cur = conn.cursor()
        cur.execute(sql, params)
        (value,) = cur.fetchone()
        conn.close()
        return value

    def counts(self):
        return tuple(self.scalar(f"SELECT COUNT(*) FROM {t}") for t in ("Checkin", "Morning_Checkin", "Alert"))

    def open(self, page=None):
        at = AppTest.from_file(str(ROOT / "Today.py"), default_timeout=30)
        at.run()
        if page:
            at.switch_page(page).run()
        self.assertFalse(at.exception, at.exception)
        return at

    def go(self, at, page):
        at.switch_page(page).run()
        self.assertFalse(at.exception, at.exception)

    def history(self, at):
        return list(at.dataframe[0].value["Bedtime"])

    def test_demo_walkthrough(self):
        # 1. Open Today: Wednesday 10:00 class -> wake 9:00 AM -> bedtime 1:00 AM Wednesday.
        at = self.open()
        m = metrics(at)
        self.assertEqual((m["Next commitment"], m["Wake time"], m["Suggested bedtime"]), ("10:00 AM", "9:00 AM", "1:00 AM"))
        self.assertIn("Wed 2026-10-21 · DEMO 1000 class", texts(at, "caption"))
        self.assertEqual(texts(at, "caption").count("Wed 2026-10-21"), 2)  # wake and bedtime dates
        self.assertEqual((m["Observed shortfall"], m["Logged nights"]), ("4h 25m below target", "2 of 7"))
        self.assertIn("Not logged: Wed 10-14, Thu 10-15, Fri 10-16, Sat 10-17, Tue 10-20", texts(at, "caption"))
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM Bedtime_Recommendation"), 0)  # nothing saved until a click
        click(at, "Calculate & save bedtime")
        self.assertEqual(self.history(at), ["Wed 2026-10-21 1:00 AM"])

        # 2. Enter the Tuesday diary: 365 in bed - 25 awake = 340 minutes.
        self.go(at, "pages/3_Daily_log.py")
        self.assertEqual(at.selectbox(key="_student_id").value, self.student_id)  # sidebar carried over
        self.assertEqual(at.date_input(key="_demo_date").value, date(2026, 10, 20))
        widget(at, "datetime_input", "Went to bed").set_value(datetime(2026, 10, 20, 0, 40))
        widget(at, "datetime_input", "Woke up").set_value(datetime(2026, 10, 20, 6, 45))
        widget(at, "number_input", "Minutes to fall asleep").set_value(15)
        widget(at, "number_input", "Times woken up").set_value(1)
        widget(at, "number_input", "Minutes awake overnight").set_value(10)
        click(at, "Save morning diary")
        self.assertIn("340 minutes asleep (5h 40m)", texts(at, "success")[0])
        self.assertIn(NEU_URL, texts(at, "warning")[0])
        before = self.counts()
        self.assertEqual(before, (3, 3, 1))
        click(at, "Save morning diary")  # duplicate click
        self.assertIn("already saved", texts(at, "error")[0])
        self.assertEqual(self.counts(), before)

        # 3. Today now shows three logged nights, 6h 45m below target, and exactly one alert.
        self.go(at, "Today.py")
        m = metrics(at)
        self.assertEqual((m["Observed shortfall"], m["Logged nights"]), ("6h 45m below target", "3 of 7"))
        self.assertIn(f"[Find@Northeastern]({NEU_URL})", texts(at, "warning")[0])
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM Alert WHERE student_id = %s", (self.student_id,)), 1)

        # 4. Refresh (a brand-new session): diary, alert and history are still there.
        at = self.open()
        m = metrics(at)
        self.assertEqual((m["Observed shortfall"], m["Logged nights"]), ("6h 45m below target", "3 of 7"))
        self.assertIn(NEU_URL, texts(at, "warning")[0])
        self.assertEqual(self.history(at), ["Wed 2026-10-21 1:00 AM"])
        self.assertEqual(self.counts(), before)

        # 5. Add an 8:00 AM Wednesday exam (the form defaults to tomorrow 8:00 AM; set it anyway).
        self.go(at, "pages/2_Schedule_and_profile.py")
        widget(at, "datetime_input", "Starts").set_value(datetime(2026, 10, 21, 8, 0))
        click(at, "Add exam")
        self.assertIn("Wed 2026-10-21 8:00 AM", list(at.dataframe[-1].value["Starts"]))

        # 6. Recalculate: wake 7:00 AM Wednesday, bedtime 11:00 PM Tuesday; history keeps both.
        self.go(at, "Today.py")
        m = metrics(at)
        self.assertEqual((m["Next commitment"], m["Wake time"], m["Suggested bedtime"]), ("8:00 AM", "7:00 AM", "11:00 PM"))
        self.assertIn("Wed 2026-10-21 · DEMO 1000 Exam", texts(at, "caption"))
        self.assertIn("Tue 2026-10-20", texts(at, "caption"))
        click(at, "Calculate & save bedtime")
        self.assertEqual(self.history(at), ["Tue 2026-10-20 11:00 PM", "Wed 2026-10-21 1:00 AM"])

    def test_free_morning_asks_for_wake_time(self):
        at = self.open()
        at.date_input(key="_demo_date").set_value(date(2026, 10, 21)).run()  # Thursday has nothing scheduled
        self.assertIn("Free morning", texts(at, "info")[0])
        self.assertFalse([b for b in at.button if b.label == "Calculate & save bedtime"])
        widget(at, "time_input", "Preferred wake time").set_value(time(9, 30)).run()
        self.assertEqual(metrics(at)["Suggested bedtime"], "1:30 AM")
        click(at, "Calculate & save bedtime")
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM Bedtime_Recommendation WHERE commitment_at IS NULL"), 1)
        self.go(at, "pages/2_Schedule_and_profile.py")  # the other page uses the same demo date on its first run
        self.assertEqual(at.date_input(key="_demo_date").value, date(2026, 10, 21))
        self.assertIn("Age 20 on Wed 2026-10-21", texts(at, "caption")[0])

    def test_trigger_and_check_errors_are_friendly(self):
        at = self.open("pages/3_Daily_log.py")
        before = self.counts()
        widget(at, "datetime_input", "Went to bed").set_value(datetime(2026, 10, 16, 23, 0))
        widget(at, "datetime_input", "Woke up").set_value(datetime(2026, 10, 17, 7, 0))  # before the 10-18 diary
        click(at, "Save morning diary")
        self.assertEqual(texts(at, "error"), ["Not saved: Morning logs must be entered in date order."])
        widget(at, "datetime_input", "Went to bed").set_value(datetime(2026, 10, 20, 8, 0))
        widget(at, "datetime_input", "Woke up").set_value(datetime(2026, 10, 20, 7, 0))  # wake before bed
        click(at, "Save morning diary")
        self.assertEqual(texts(at, "error"), ["Wake time must be after bedtime."])
        self.assertEqual(self.counts(), before)

    def test_evening_study_and_beverage(self):
        at = self.open("pages/3_Daily_log.py")
        widget(at, "number_input", "Study minutes: DEMO 1000-01").set_value(45)
        click(at, "Save evening diary")
        self.assertIn("Saved the evening", texts(at, "success")[0])
        self.assertEqual(self.scalar("SELECT SUM(minutes) FROM Study_Log"), 45)
        click(at, "Save evening diary")
        self.assertIn("already saved", texts(at, "error")[0])
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM Evening_Checkin"), 1)
        click(at, "+1 beverage")
        click(at, "+1 beverage")
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM Caffeine_Log WHERE student_id = %s", (self.student_id,)), 2)
        self.assertIn("2 drinks", texts(at, "caption")[-1])

    def test_evening_last_meal_after_midnight_is_next_date(self):
        at = self.open("pages/3_Daily_log.py")
        for evening, meal in ((date(2026, 10, 19), time(0, 30)), (date(2026, 10, 20), time(21, 15))):
            widget(at, "date_input", "Evening of").set_value(evening)
            widget(at, "time_input", "Last meal (optional)").set_value(meal)
            click(at, "Save evening diary")
        meals = self.scalar("SELECT GROUP_CONCAT(e.last_meal_time ORDER BY c.log_date) FROM Evening_Checkin e"
                            " JOIN Checkin c ON c.checkin_id = e.checkin_id")
        self.assertEqual(meals, "2026-10-20 00:30:00,2026-10-20 21:15:00")

    def test_profile_target_checked_against_guideline_and_enrollment(self):
        at = self.open("pages/2_Schedule_and_profile.py")
        self.assertIn("guideline 7h 0m or more", texts(at, "caption")[0])  # age 20 on the demo date
        widget(at, "number_input", "Sleep target (minutes)").set_value(360)
        click(at, "Save profile")
        self.assertIn("outside the guideline", texts(at, "error")[0])
        self.assertEqual(self.scalar("SELECT target_min FROM Student WHERE student_id = %s", (self.student_id,)), 480)
        widget(at, "number_input", "Sleep target (minutes)").set_value(450)
        widget(at, "selectbox", "Chronotype").set_value("night_owl")
        click(at, "Save profile")
        self.assertEqual(texts(at, "success"), ["Profile saved."])
        self.assertEqual(self.scalar("SELECT CONCAT(target_min, chronotype) FROM Student WHERE student_id = %s",
                                     (self.student_id,)), "450night_owl")
        click(at, "Remove DEMO 1000-01")
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM Enrollment"), 0)
        click(at, "Enroll")
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM Enrollment"), 1)


if __name__ == "__main__":
    unittest.main()
