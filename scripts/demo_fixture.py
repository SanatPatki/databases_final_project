"""Demo fixture: one fictional student, one Wednesday 10:00 class, Sunday and Monday morning diaries.

Demo clock: Tuesday 2026-10-20. Tuesday morning is left open for the presenter.
Run through scripts/reset_demo.py; load() is also used by tests/test_demo_path.py.
"""
import sys
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import db  # noqa: E402

PSEUDONYM = "Demo Student"
COURSE_CODE = "DEMO 1000"

# (log_date = wake date, bed, wake, latency, awakenings, awake, quality, sleepiness); oldest first.
MORNINGS = [
    (date(2026, 10, 18), datetime(2026, 10, 17, 23, 50), datetime(2026, 10, 18, 6, 5), 20, 2, 10, 2, 4),  # 375-30 = 345
    (date(2026, 10, 19), datetime(2026, 10, 19, 0, 10), datetime(2026, 10, 19, 6, 30), 20, 2, 10, 2, 4),  # 380-30 = 350
]


def load(conn):
    """Insert the fixture into the connected database; returns (student_id, section_id)."""
    cur = conn.cursor()
    cur.execute("INSERT INTO Student (pseudonym, dob, chronotype, target_min, data_source)"
                " VALUES (%s, %s, 'neutral', 480, 'simulated')", (PSEUDONYM, date(2006, 3, 15)))
    student_id = cur.lastrowid
    cur.execute("INSERT INTO Course (code, title) VALUES (%s, %s)", (COURSE_CODE, "Rested Demo Seminar"))
    cur.execute("INSERT INTO Section (course_id, semester, section_code) VALUES (%s, 'Fall 2026', '01')",
                (cur.lastrowid,))
    section_id = cur.lastrowid
    cur.execute("INSERT INTO Enrollment (student_id, section_id) VALUES (%s, %s)", (student_id, section_id))
    cur.execute("INSERT INTO Class_Meeting (section_id, weekday, start_time, end_time, first_date, last_date)"
                " VALUES (%s, 3, '10:00', '11:05', '2026-09-09', '2026-12-09')", (section_id,))  # Wednesdays
    conn.commit()
    cur.close()
    for row in MORNINGS:
        db.insert_morning(conn, student_id, *row)
    return student_id, section_id


if __name__ == "__main__":
    conn = db.connect("rested_demo")
    print("demo student_id, section_id =", load(conn))
    conn.close()
