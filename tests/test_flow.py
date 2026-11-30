"""The steps that guide a student: setting up, then the three steps of each day (ui.day_steps and the pages).

Uses the same disposable database as test_app.py (the pages read DB_NAME, which that module sets on import).
Run: .venv/bin/python -m unittest discover tests
"""
import re
import sys
import unittest
import unittest.mock
from datetime import date, datetime, time
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests import test_app as app  # noqa: E402  (a module import, so its tests aren't collected twice)
from tests.dbcase import DatabaseTest  # noqa: E402
import db  # noqa: E402
import ui  # noqa: E402
from scripts import demo_fixture  # noqa: E402

TUESDAY = app.DEMO_DATE
WEDNESDAY = date(2026, 10, 21)


class FlowTest(DatabaseTest):
    TEST_DB = app.TEST_DB

    def setUp(self):
        super().setUp()
        self.student_id, self.section_id = demo_fixture.load(self.conn)

    def statuses(self, day=TUESDAY, student_id=None):
        self.conn.commit()  # end any open snapshot so we read the latest committed state
        steps = ui.day_steps(self.conn, student_id or self.student_id, day)
        self.assertLessEqual(sum(s["is_next"] for s in steps), 1)  # never two things to do next
        return [s["status"] for s in steps]

    def next_label(self, day=TUESDAY):
        self.conn.commit()
        return next((s["label"] for s in ui.day_steps(self.conn, self.student_id, day) if s["is_next"]), None)

    def morning(self, day=TUESDAY):
        db.insert_morning(self.conn, self.student_id, day, datetime.combine(day, time(0, 40)),
                          datetime.combine(day, time(6, 45)), 15, 1, 10, 2, 4)

    def save_plan(self, day=TUESDAY, preferred_wake=None):
        nxt = db.next_commitment(self.conn, self.student_id, day)
        db.save_recommendation(self.conn, self.student_id, day, commitment_at=nxt["commitment_at"] if nxt else None,
                               preferred_wake=preferred_wake)

    def execute(self, sql, params=()):
        with db.transaction(self.conn) as cur:
            cur.execute(sql, params)

    open = app.AppWalkthroughTest.open
    go = app.AppWalkthroughTest.go

    # ---------------------------------------------------------------- statuses
    def test_steps_advance_through_the_day(self):
        self.assertEqual(self.statuses(), ["Next", "To do", "To do"])
        self.morning()
        self.assertEqual(self.statuses(), ["Done", "Next", "To do"])
        self.save_plan()
        self.assertEqual(self.statuses(), ["Done", "Done", "Next"])
        db.insert_evening(self.conn, self.student_id, TUESDAY, 3, 3, 3)
        self.assertEqual(self.statuses(), ["Done", "Done", "Done"])
        self.assertIsNone(self.next_label())

    def test_steps_can_be_done_in_any_order(self):
        db.insert_evening(self.conn, self.student_id, TUESDAY, 3, 3, 3)
        self.save_plan()
        self.assertEqual(self.statuses(), ["Next", "Done", "Done"])

    def test_new_exam_makes_the_saved_plan_out_of_date(self):
        self.morning()
        self.save_plan()
        self.execute("INSERT INTO Assessment (section_id, assessment_type, title, starts_at, points_possible)"
                     " VALUES (%s, 'exam', 'Midterm', '2026-10-21 08:00', 100)", (self.section_id,))
        self.assertEqual(self.statuses(), ["Done", "Plan changed", "To do"])
        self.assertEqual(self.next_label(), "Save tonight's plan")
        self.save_plan()
        self.assertEqual(self.statuses(), ["Done", "Done", "Next"])

    def test_new_target_or_chronotype_makes_the_saved_plan_out_of_date(self):
        for change in ("target_min = 450", "chronotype = 'night_owl'"):
            with self.subTest(change=change):
                self.save_plan()
                self.assertEqual(self.statuses()[1], "Done")
                self.execute(f"UPDATE Student SET {change} WHERE student_id = %s", (self.student_id,))
                self.assertEqual(self.statuses()[1], "Plan changed")

    def test_free_morning_plan(self):
        self.save_plan(WEDNESDAY, preferred_wake=datetime(2026, 10, 22, 9, 30))  # Thursday has nothing scheduled
        self.assertEqual(self.statuses(WEDNESDAY)[1], "Done")
        self.execute("UPDATE Student SET target_min = 450 WHERE student_id = %s", (self.student_id,))
        self.assertEqual(self.statuses(WEDNESDAY)[1], "Plan changed")
        self.save_plan(WEDNESDAY, preferred_wake=datetime(2026, 10, 22, 9, 30))
        self.execute("INSERT INTO Assessment (section_id, assessment_type, title, starts_at, points_possible)"
                     " VALUES (%s, 'exam', 'Midterm', '2026-10-22 10:30', 100)", (self.section_id,))
        # Same wake time and bedtime, but it is no longer a free morning.
        self.assertEqual(self.statuses(WEDNESDAY)[1], "Plan changed")

    def test_missed_morning_is_never_next(self):
        self.assertEqual(self.statuses(date(2026, 10, 17)), ["Missed", "Next", "To do"])  # 10-18 is already logged

    def test_without_classes_the_plan_step_leads_to_classes(self):
        student_id = db.create_student(self.conn, "Avery", date(2005, 5, 5), "neutral", 480)
        self.assertEqual(self.statuses(student_id=student_id), ["Next", "Needs a class", "To do"])
        self.assertEqual(ui.day_steps(self.conn, student_id, TUESDAY)[1]["page"], "views/classes.py")

    def test_plan_for_matches_what_is_saved(self):
        self.execute("UPDATE Student SET chronotype = 'night_owl' WHERE student_id = %s", (self.student_id,))
        for kwargs in (dict(commitment_at=datetime(2026, 10, 21, 10)), dict(preferred_wake=datetime(2026, 10, 21, 9))):
            with self.subTest(kwargs=kwargs):
                plan = ui.plan_for(self.conn, self.student_id, **kwargs)
                saved = db.save_recommendation(self.conn, self.student_id, TUESDAY, **kwargs)
                self.assertEqual((plan["wake_at"], plan["bedtime"]), (saved["wake_at"], saved["suggested_bedtime"]))
                self.assertEqual((plan["target_min"], plan["buffer_min"], plan["winddown_min"]), (480, 60, 15))

    # ---------------------------------------------------------------- pages
    def test_each_save_leads_to_the_next_step(self):
        at = self.open("views/sleep_diary.py")
        self.assertFalse([label for label in app.links(at) if label.startswith("Next:")])  # nothing saved yet
        app.click(at, "Save morning diary")
        self.assertIn("Next: save tonight's plan", app.links(at))
        self.go(at, "views/today.py")
        app.click(at, "Save tonight's plan")
        self.assertIn("Next: log your evening", app.links(at))
        self.assertEqual(app.texts(at, "caption")[:6],  # the steps at the top already count the plan just saved
                         ["1 · Morning", "Done", "2 · Any time", "Done", "3 · Evening", "Next"])
        self.go(at, "views/sleep_diary.py")
        app.click(at, "Save evening diary")
        self.assertIn("**All three steps are done.**", app.texts(at, "markdown"))

    def test_step_links_open_their_diary_tab_in_both_directions(self):
        at = self.open("views/sleep_diary.py")
        for tab in ("Evening", "Morning", "Evening"):
            at.query_params["diary"] = tab  # what a step's link puts in the URL
            at.run()
            self.assertFalse(at.exception, at.exception)
            self.assertEqual(at.session_state["diary"], tab)
            self.assertNotIn("diary", at.query_params)  # used once, so clicking another tab afterwards still works
        at.query_params["diary"] = "Nonsense"
        at.run()
        self.assertFalse(at.exception, at.exception)

    def test_last_night_is_not_drawn_as_zero_when_it_is_not_logged(self):
        at = self.open()
        self.assertIn("Log last night", app.links(at))
        html = " ".join(e.proto.body for e in at.get("html"))
        self.assertIn("Not logged", html)
        self.assertNotIn("% of target", html)
        self.morning()
        html = " ".join(e.proto.body for e in self.open().get("html"))
        self.assertIn("71% of target", html)  # 340 of 480
        self.assertIn("8h sleep target", html)

    def test_week_chart_keeps_the_days_in_order_and_shows_gaps(self):
        (html,) = [e.proto.body for e in self.open().get("html") if 'class="week"' in e.proto.body]
        self.assertEqual(re.findall(r"<span>(\w{3})<br>([\d-]+)</span>", html),  # logged nights are 10-18 and 10-19
                         [("Wed", "10-14"), ("Thu", "10-15"), ("Fri", "10-16"), ("Sat", "10-17"), ("Sun", "10-18"),
                          ("Mon", "10-19"), ("Tue", "10-20")])
        self.assertEqual(re.findall(r"No log|\dh \d+m", html), ["No log"] * 4 + ["5h 45m", "5h 50m", "No log"])
        self.assertEqual(html.count('<i style="height'), 2)  # a night that wasn't logged has no bar

    # ---------------------------------------------------------------- sign-up
    def sign_up(self):
        at = app.AppTest.from_file(str(app.ROOT / "app.py"), default_timeout=30).run()
        self.assertFalse(at.exception, at.exception)
        return at

    def shown(self, at):
        """The question on screen, from the one CSS rule that reveals it."""
        (n,) = re.findall(r"<style>\.st-key-question_(\d)\.", " ".join(e.proto.body for e in at.get("html")))
        self.assertIn(f"Question {n} of 4", " ".join(e.proto.body for e in at.get("html")))
        return int(n)

    def test_sign_up_asks_one_question_at_a_time_and_keeps_answers(self):
        at = self.sign_up()
        self.assertEqual(self.shown(at), 1)
        app.click(at, "Next")
        self.assertEqual((self.shown(at), app.texts(at, "error")), (1, ["Pseudonym can't be empty."]))
        app.widget(at, "text_input", "Pseudonym (never a real name)").set_value("Demo Student")
        app.click(at, "Next")
        self.assertEqual((self.shown(at), app.texts(at, "error")), (1, ["That pseudonym is already taken."]))
        app.widget(at, "text_input", "Pseudonym (never a real name)").set_value("Avery")
        app.click(at, "Next")
        self.assertEqual((self.shown(at), app.texts(at, "error")), (2, []))
        app.click(at, "Next")
        self.assertEqual((self.shown(at), app.texts(at, "error")), (2, ["Enter your date of birth."]))
        app.click(at, "Back")
        self.assertEqual(self.shown(at), 1)
        app.click(at, "Next")  # the name is still there
        app.widget(at, "date_input", "Date of birth").set_value(date(2005, 5, 5))
        app.click(at, "Next")
        self.assertEqual(self.shown(at), 3)
        app.widget(at, "radio", "Chronotype").set_value("night_owl")
        app.click(at, "Next")
        self.assertEqual(self.shown(at), 4)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM Student WHERE pseudonym = 'Avery'"), 0)  # not saved yet
        app.click(at, "Create profile")
        self.assertEqual(app.texts(at, "title"), ["Your classes"])
        self.assertEqual(self.scalar("SELECT CONCAT(dob, chronotype, target_min) FROM Student"
                                     " WHERE pseudonym = 'Avery'"), "2005-05-05night_owl480")

    def test_birthday_covers_every_age_with_a_guideline(self):
        dob = app.widget(self.sign_up(), "date_input", "Date of birth")
        today = date.today()
        self.assertEqual((ui.age_on(dob.min, today), ui.age_on(dob.max, today)), (60, 13))
        # Streamlit's year menu lists the 20 years ending at the latest one allowed.
        self.assertTrue(dob.max.year - 19 <= 2002 and dob.max.year >= 2008)  # the simulated students' birth years

    def test_profile_with_a_birthday_outside_the_guidelines_still_opens(self):
        self.execute("UPDATE Student SET dob = '1950-01-01' WHERE student_id = %s", (self.student_id,))
        at = self.open("views/profile.py")
        self.assertEqual(app.widget(at, "date_input", "Date of birth").value, date(1950, 1, 1))

    # ---------------------------------------------------------------- charts and tables
    def test_stylesheet_has_nothing_that_looks_like_a_tag(self):
        self.assertNotRegex(ui.STYLE.read_text(), r"<[/\w!]")  # st.html would silently drop the whole file

    def html(self, draw):
        with unittest.mock.patch.object(ui.st, "html") as out:
            draw()
        return out.call_args[0][0]

    def test_bar_chart_shares_one_zero_line_and_scale(self):
        html = self.html(lambda: ui.bar_chart([("a", -2.0, True), ("b", 6.0, False), ("c", 0.0, False)], "x"))
        self.assertEqual(re.findall(r'style="(left|right): ([\d.]+)%; width: ([\d.]+)%', html),
                         [("right", "75.00", "25.00"), ("left", "25.00", "75.00"), ("left", "25.00", "0.00")])
        self.assertEqual(re.findall(r"<b>(.*?)</b>", html), ["-2", "6", "0"])

    def test_result_table_shows_values_unchanged_and_escapes_text(self):
        df = pd.DataFrame({"student": ["<b>x</b>", None], "n_nights": [1755, 2], "diff": [10.4, None]})
        html = self.html(lambda: ui.result_table(df, {"n_nights": "Nights"}))
        self.assertEqual(re.findall(r"<td.*?>(.*?)</td>", html),
                         ["&lt;b&gt;x&lt;/b&gt;", "1,755", "10.4", "–", "2", "–"])
        self.assertIn("Nights<code>n_nights</code>", html)

    def test_both_daily_pages_show_the_day_being_viewed(self):
        for page in ("views/today.py", "views/sleep_diary.py"):
            self.assertIn("Viewing **Tue 2026-10-20**", app.texts(self.open(page), "markdown"))

    def test_setup_progress_stays_until_the_plan_is_opened(self):
        student_id = db.create_student(self.conn, "Avery", date(2005, 5, 5), "neutral", 480)
        at = self.open(student_id=student_id)  # no classes: opens on Your classes
        self.assertIn("**2. Your classes**", app.texts(at, "markdown"))
        app.click(at, "Enroll")
        self.assertIn("Ready", app.texts(at, "caption"))
        self.go(at, "views/today.py")
        self.go(at, "views/classes.py")
        self.assertNotIn("**2. Your classes**", app.texts(at, "markdown"))

    def test_insights_runs_every_question_on_both_sources(self):
        at = self.open("views/insights.py")
        for qid in ("q1", "q2", "q3", "q4", "q5", "q6"):
            for source in ("simulated", "pilot"):
                with self.subTest(qid=qid, source=source):
                    app.widget(at, "selectbox", "Question").set_value(qid)
                    app.widget(at, "radio", "Data source").set_value(source).run()
                    self.assertFalse(at.exception, at.exception)
                    (table,) = [e.proto.body for e in at.get("html") if 'class="result"' in e.proto.body]
                    columns = re.findall(r"<code>(.*?)</code>", table)
                    self.assertTrue(columns)
                    for column in columns:  # every column has a readable heading
                        self.assertNotIn(f">{column.replace('_', ' ')}<code>", table)


if __name__ == "__main__":
    unittest.main()
