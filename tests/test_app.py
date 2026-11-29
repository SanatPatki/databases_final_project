"""The demo walkthrough from docs/prototype_plan.md driven through the Streamlit pages (streamlit.testing AppTest).

Each test rebuilds the disposable database `rested_test_app` (never rested or rested_demo) and loads the demo fixture.
Run: .venv/bin/python -m unittest discover tests
"""
import os
import sys
import unittest
from datetime import date, datetime, time, timedelta
from pathlib import Path

TEST_DB = "rested_test_app"
os.environ["DB_NAME"] = TEST_DB  # the pages call db.connect(), which reads DB_NAME; set before anything connects

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from streamlit.testing.v1 import AppTest  # noqa: E402

import db  # noqa: E402
from scripts import demo_fixture  # noqa: E402

NEU_URL = "https://healthandwellness.northeastern.edu/findnortheastern/"
DEMO_DATE = date(2026, 10, 20)


def widget(at, kind, label):
    (w,) = [w for w in getattr(at, kind) if w.label == label]
    return w


def click(at, label):
    widget(at, "button", label).click().run()
    assert not at.exception, at.exception


def buttons(at, label):
    return [b for b in at.button if b.label == label]


def links(at):
    return [link.label for link in at.get("page_link")]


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

    def open(self, page=None, student_id=None, day=DEMO_DATE):
        # A returning visitor: the student (default: the demo student) is in the URL, viewing `day`.
        at = AppTest.from_file(str(ROOT / "Today.py"), default_timeout=30)
        at.query_params["student"] = str(student_id or self.student_id)
        at.session_state["demo_date"] = day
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
        click(at, "Save tonight's plan")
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
        self.assertFalse(buttons(at, "Save morning diary"))  # the saved day shows its summary, not the form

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
        click(at, "Add assessment")  # type defaults to exam
        self.assertIn("Wed 2026-10-21 8:00 AM", list(at.dataframe[-1].value["Starts"]))

        # 6. Recalculate: wake 7:00 AM Wednesday, bedtime 11:00 PM Tuesday; history keeps both.
        self.go(at, "Today.py")
        m = metrics(at)
        self.assertEqual((m["Next commitment"], m["Wake time"], m["Suggested bedtime"]), ("8:00 AM", "7:00 AM", "11:00 PM"))
        self.assertIn("Wed 2026-10-21 · DEMO 1000 Exam", texts(at, "caption"))
        self.assertIn("Tue 2026-10-20", texts(at, "caption"))
        click(at, "Save tonight's plan")
        self.assertEqual(self.history(at), ["Tue 2026-10-20 11:00 PM", "Wed 2026-10-21 1:00 AM"])

    def test_free_morning_asks_for_wake_time(self):
        at = self.open()
        at.date_input(key="_demo_date").set_value(date(2026, 10, 21)).run()  # Thursday has nothing scheduled
        self.assertIn("Free morning", texts(at, "info")[0])
        self.assertFalse([b for b in at.button if b.label == "Save tonight's plan"])
        widget(at, "time_input", "Preferred wake time").set_value(time(9, 30)).run()
        self.assertEqual(metrics(at)["Suggested bedtime"], "1:30 AM")
        click(at, "Save tonight's plan")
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
        self.assertIn("Evening of Tue 2026-10-20 is saved", texts(at, "info")[0])
        self.assertIn("45 min study", texts(at, "info")[0])
        self.assertFalse(buttons(at, "Save evening diary"))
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
        self.assertIn("guideline 7 hours or more", texts(at, "caption")[0])  # age 20 on the demo date
        widget(at, "number_input", "Sleep target (hours)").set_value(6.0)
        click(at, "Save profile")
        self.assertIn("outside the guideline", texts(at, "error")[0])
        self.assertEqual(self.scalar("SELECT target_min FROM Student WHERE student_id = %s", (self.student_id,)), 480)
        widget(at, "number_input", "Sleep target (hours)").set_value(7.5)
        widget(at, "selectbox", "Chronotype").set_value("night_owl")
        click(at, "Save profile")
        self.assertEqual(texts(at, "success"), ["Profile saved."])
        self.assertEqual(self.scalar("SELECT CONCAT(target_min, chronotype) FROM Student WHERE student_id = %s",
                                     (self.student_id,)), "450night_owl")
        click(at, "Remove DEMO 1000-01")
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM Enrollment"), 0)
        click(at, "Enroll")
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM Enrollment"), 1)

    def test_first_visit_creates_profile(self):
        conn = db.connect(TEST_DB)
        conn.cursor().execute("INSERT INTO Student (pseudonym, dob, data_source) VALUES ('Cohort 1', '2005-01-01', 'simulated')")
        conn.commit()
        conn.close()
        at = AppTest.from_file(str(ROOT / "Today.py"), default_timeout=30)  # no ?student= and no session yet
        at.run()
        self.assertEqual(texts(at, "title"), ["Get started"])
        widget(at, "text_input", "Pseudonym (never a real name)").set_value("Avery")
        widget(at, "date_input", "Date of birth").set_value(date(2005, 5, 5))
        widget(at, "number_input", "Sleep target (hours)").set_value(6.0)
        click(at, "Create profile")
        self.assertIn("outside the guideline", texts(at, "error")[0])
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM Student WHERE pseudonym = 'Avery'"), 0)

        widget(at, "number_input", "Sleep target (hours)").set_value(8.0)
        click(at, "Create profile")
        self.assertEqual(texts(at, "title"), ["Schedule and profile"])
        new_id = self.scalar("SELECT student_id FROM Student WHERE pseudonym = 'Avery' AND data_source = 'pilot'")
        self.assertEqual(at.selectbox(key="_student_id").value, new_id)
        self.assertEqual(at.selectbox(key="_student_id").options, ["Avery", "Demo Student"])  # no cohort students
        self.assertEqual(at.query_params["student"], str(new_id))  # a refresh comes back to the same student
        self.assertEqual(widget(at, "date_input", "View another day").value, date.today())

    def test_get_started_duplicate_and_continue_existing(self):
        at = AppTest.from_file(str(ROOT / "Today.py"), default_timeout=30)  # first visit lands on Get started
        at.run()
        widget(at, "text_input", "Pseudonym (never a real name)").set_value("Demo Student")
        widget(at, "date_input", "Date of birth").set_value(date(2005, 5, 5))
        click(at, "Create profile")
        self.assertEqual(texts(at, "error"), ["That pseudonym is already taken."])
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM Student"), 1)
        click(at, "Continue")
        self.assertEqual(texts(at, "title"), ["Today"])
        self.assertEqual(at.query_params["student"], str(self.student_id))

    def test_url_with_unknown_student_goes_to_get_started(self):
        at = AppTest.from_file(str(ROOT / "Today.py"), default_timeout=30)
        at.query_params["student"] = "999"
        at.run()
        self.assertFalse(at.exception, at.exception)
        self.assertEqual(texts(at, "title"), ["Get started"])

    # ---------------------------------------------------------------- semester setup and daily use
    def pilot(self, pseudonym="Avery"):
        conn = db.connect(TEST_DB)
        student_id = db.create_student(conn, pseudonym, date(2005, 5, 5), "neutral", 480)
        conn.close()
        return student_id

    def add_class(self, at, code, days, start=time(9, 0), end=time(9, 50)):
        widget(at, "text_input", "Course code").set_value(code)
        widget(at, "text_input", "Course title").set_value("Database Design")
        widget(at, "multiselect", "Days").set_value(days)
        widget(at, "time_input", "Start time").set_value(start)
        widget(at, "time_input", "End time").set_value(end)
        click(at, "Add class")

    def test_new_student_adds_class_and_today_plans_around_it(self):
        at = AppTest.from_file(str(ROOT / "Today.py"), default_timeout=30)
        at.run()  # first visit: Get started
        widget(at, "text_input", "Pseudonym (never a real name)").set_value("Avery")
        widget(at, "date_input", "Date of birth").set_value(date(2005, 5, 5))
        click(at, "Create profile")
        self.assertEqual(texts(at, "title"), ["Schedule and profile"])
        self.assertIn("Set up your semester", texts(at, "info")[0])
        self.assertIn("Open Today", links(at))
        at.date_input(key="_demo_date").set_value(DEMO_DATE).run()
        self.add_class(at, "CS 3200", [2, 3])  # Tue, Wed 9:00
        self.assertIn("Added CS 3200-01: Tue, Wed 9:00 AM to 9:50 AM", texts(at, "success")[0])
        self.assertFalse([t for t in texts(at, "info") if "Set up your semester" in t])  # checklist done
        self.assertEqual(list(at.dataframe[0].value["Day"]), ["Tue", "Wed"])  # the meetings table is up to date

        self.go(at, "Today.py")
        m = metrics(at)
        self.assertEqual((m["Next commitment"], m["Wake time"]), ("9:00 AM", "8:00 AM"))
        self.assertIn("Wed 2026-10-21 · CS 3200 class", texts(at, "caption"))
        self.assertNotIn("Logged nights", m)  # nothing logged yet: one line linking to Daily log instead
        self.assertIn("No nights logged this week yet. Log last night's sleep in Daily log", links(at))

    def test_joining_an_existing_section_says_meetings_are_inherited(self):
        at = self.open("pages/2_Schedule_and_profile.py", student_id=self.pilot())
        self.add_class(at, demo_fixture.COURSE_CODE, [1], time(7, 0), time(8, 0))
        self.assertIn("already in Rested, so you joined it and inherited its meetings and assessments",
                      texts(at, "info")[0])
        self.assertIn("The days and times you typed were not used.", texts(at, "info")[0])
        self.assertEqual(list(at.dataframe[0].value["Day"]), ["Wed"])  # the fixture's meeting, not Monday
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM Class_Meeting"), 1)

    def test_add_class_errors_are_friendly(self):
        at = self.open("pages/2_Schedule_and_profile.py", student_id=self.pilot())
        self.add_class(at, "CS 3200", [], time(9, 0), time(9, 50))
        self.assertEqual(texts(at, "error"), ["Pick at least one day."])
        self.add_class(at, "CS 3200", [2], time(9, 50), time(9, 0))
        self.assertEqual(texts(at, "error"), ["End time must be after start time."])
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM Course WHERE code = 'CS 3200'"), 0)

    def test_add_quiz_and_upcoming_assessments_first(self):
        conn = db.connect(TEST_DB)
        cur = conn.cursor()
        for title, starts in (("Quiz 1", datetime(2026, 10, 1, 9)), ("Midterm", datetime(2026, 10, 8, 9))):
            cur.execute("INSERT INTO Assessment (section_id, assessment_type, title, starts_at, points_possible)"
                        " VALUES (%s, 'exam', %s, %s, 100)", (self.section_id, title, starts))
        conn.commit()
        conn.close()
        at = self.open("pages/2_Schedule_and_profile.py")
        widget(at, "selectbox", "Type").set_value("quiz")
        widget(at, "text_input", "Title (optional)").set_value("Quiz 3")
        widget(at, "datetime_input", "Starts").set_value(datetime(2026, 10, 22, 9, 0))
        click(at, "Add assessment")
        self.assertIn("Quiz 3 (quiz)", texts(at, "success")[0])
        self.assertEqual(self.scalar("SELECT assessment_type FROM Assessment WHERE title = 'Quiz 3'"), "quiz")
        table = at.dataframe[-1].value
        self.assertEqual(list(zip(table["When"], table["Title"])),
                         [("Upcoming", "Quiz 3"), ("Past", "Midterm"), ("Past", "Quiz 1")])

    def test_today_without_classes(self):
        at = self.open(student_id=self.pilot())
        self.assertIn("No classes yet", texts(at, "info")[0])
        self.assertFalse([t for t in texts(at, "info") if "Free morning" in t])
        self.assertIn("Add your classes", links(at))
        self.assertFalse(buttons(at, "Save tonight's plan"))

    def test_daily_log_saved_summary_and_next_loggable_date(self):
        at = self.open("pages/3_Daily_log.py", day=date(2026, 10, 19))  # the fixture logged this morning
        self.assertIn("Morning of Mon 2026-10-19 is saved", texts(at, "info")[0])
        self.assertFalse(buttons(at, "Save morning diary"))
        for day in (DEMO_DATE, date(2026, 10, 25)):  # the day after the latest log, even when viewing later
            at.date_input(key="_demo_date").set_value(day).run()
            self.assertIn("Latest morning logged: Mon 2026-10-19.", texts(at, "caption")[0])
            self.assertEqual(widget(at, "datetime_input", "Woke up").value, datetime(2026, 10, 20, 7, 0))
        at.date_input(key="_demo_date").set_value(date(2026, 10, 17)).run()  # before the latest log
        self.assertIn("can't be added now", texts(at, "info")[0])
        self.assertFalse(buttons(at, "Save morning diary"))

    def test_catch_up_three_short_nights_gives_one_alert(self):
        student_id = self.pilot()
        at = self.open("pages/3_Daily_log.py", student_id=student_id)
        self.assertIn("No mornings logged yet.", texts(at, "caption")[0])
        self.assertEqual(widget(at, "datetime_input", "Woke up").value, datetime(2026, 10, 20, 7, 0))
        widget(at, "datetime_input", "Went to bed").set_value(datetime(2026, 10, 17, 23, 0))
        widget(at, "datetime_input", "Woke up").set_value(datetime(2026, 10, 18, 7, 0))
        for wake in (date(2026, 10, 18), date(2026, 10, 19), date(2026, 10, 20)):
            widget(at, "number_input", "Minutes to fall asleep").set_value(150)  # 480 in bed - 150 = 330, short
            click(at, "Save morning diary")
            self.assertIn(f"Saved {wake:%a %Y-%m-%d}: **330 minutes asleep", texts(at, "success")[0])
            if wake < DEMO_DATE:  # the form moves on to the next date by itself
                self.assertEqual(widget(at, "datetime_input", "Woke up").value,
                                 datetime.combine(wake + timedelta(days=1), time(7, 0)))
        self.assertIn(NEU_URL, texts(at, "warning")[0])
        self.assertFalse(buttons(at, "Save morning diary"))
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM Alert WHERE student_id = %s", (student_id,)), 1)


if __name__ == "__main__":
    unittest.main()
