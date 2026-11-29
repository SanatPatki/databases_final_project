"""Database access for Rested: connection, schema build, and the transactional write paths the app uses.

autocommit is OFF. Every write function here commits on success and rolls back everything on failure.
"""
import os
import re
from contextlib import contextmanager
from pathlib import Path

import mysql.connector

ROOT = Path(__file__).resolve().parent
SQL_DIR = ROOT / "db"


def _load_env(path=ROOT / ".env"):
    """Minimal .env reader: KEY=VALUE lines; existing environment variables win."""
    if path.exists():
        for line in path.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip())


def _params():
    _load_env()
    return dict(host=os.environ.get("DB_HOST", "127.0.0.1"), port=int(os.environ.get("DB_PORT", "3306")),
                user=os.environ.get("DB_USER", "root"), password=os.environ.get("DB_PASSWORD", ""))


def connect(database=None):
    """Connection to `database` (default: DB_NAME from .env), autocommit off."""
    return mysql.connector.connect(**_params(), database=database or os.environ["DB_NAME"], autocommit=False)


def rows(conn, sql, params=()):
    """Run one SELECT; returns its rows as dicts."""
    cur = conn.cursor(dictionary=True)
    cur.execute(sql, params)
    out = cur.fetchall()
    cur.close()
    return out


# ---------------------------------------------------------------- schema build

def statements(sql):
    """Split a SQL file into statements, honouring Workbench/mysql-client `DELIMITER` lines.
    A statement ends at a line ending with the current delimiter (a trailing `-- comment` is allowed)."""
    delimiter, buf = ";", []
    for line in sql.splitlines():
        stripped = line.strip()
        if not buf and (not stripped or stripped.startswith("--")):
            continue
        if stripped.upper().startswith("DELIMITER "):
            delimiter = stripped.split()[1]
            continue
        code = re.sub(r"(^|\s)--(\s.*)?$", "", stripped).rstrip()
        if code.endswith(delimiter):
            buf.append(code[: -len(delimiter)])
            yield "\n".join(buf)
            buf = []
        else:
            buf.append(line)
    if "".join(buf).strip():
        raise ValueError(f"SQL ends without a delimiter: {buf[0]!r}")


def build(name, drop=False):
    """CREATE DATABASE `name` (optionally dropping it first) and apply db/*.sql in filename order."""
    if not re.fullmatch(r"\w+", name):
        raise ValueError(f"bad database name {name!r}")
    conn = mysql.connector.connect(**_params(), autocommit=True)
    try:
        cur = conn.cursor()
        if drop:
            cur.execute(f"DROP DATABASE IF EXISTS `{name}`")
        cur.execute(f"CREATE DATABASE IF NOT EXISTS `{name}`")
        cur.execute(f"USE `{name}`")
        for path in sorted(SQL_DIR.glob("*.sql")):
            for stmt in statements(path.read_text()):
                cur.execute(stmt)
    finally:
        conn.close()


# ---------------------------------------------------------------- write paths

@contextmanager
def transaction(conn):
    cur = conn.cursor()
    try:
        yield cur
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        cur.close()


def create_student(conn, pseudonym, dob, chronotype, target_min):
    """Insert a profile someone created for themselves (data_source 'pilot'); returns student_id.
    A pseudonym that is already taken raises mysql.connector.IntegrityError."""
    with transaction(conn) as cur:
        cur.execute("INSERT INTO Student (pseudonym, dob, chronotype, target_min, data_source)"
                    " VALUES (%s, %s, %s, %s, 'pilot')", (pseudonym, dob, chronotype, target_min))
        student_id = cur.lastrowid
    return student_id


def add_class(conn, student_id, code, title, semester, section_code, weekdays, start_time, end_time,
              first_date, last_date):
    """Enrol a student in a class in one transaction; returns (section_id, created).
    Finds the Course by code (title is used only for a new course) and the Section by (course, semester,
    section_code), creating either if missing. Only a new section (created=True) gets Class_Meeting rows, one per
    ISO weekday in `weekdays` (1 = Mon ... 7 = Sun). Sections are shared, so a student joining an existing one
    inherits its meetings and assessments and the meeting arguments are ignored. Any failure rolls back everything,
    including a course or section created on the way."""
    # ponytail: two people creating the same new course at once makes the second one fail with a duplicate-key
    # error (nothing is half-saved); retrying succeeds.
    with transaction(conn) as cur:
        cur.execute("SELECT course_id FROM Course WHERE code = %s", (code,))
        row = cur.fetchone()
        if row:
            (course_id,) = row
        else:
            cur.execute("INSERT INTO Course (code, title) VALUES (%s, %s)", (code, title))
            course_id = cur.lastrowid
        cur.execute("SELECT section_id FROM Section WHERE course_id = %s AND semester = %s AND section_code = %s",
                    (course_id, semester, section_code))
        row = cur.fetchone()
        created = row is None
        if created:
            cur.execute("INSERT INTO Section (course_id, semester, section_code) VALUES (%s, %s, %s)",
                        (course_id, semester, section_code))
            section_id = cur.lastrowid
            for weekday in weekdays:
                cur.execute("INSERT INTO Class_Meeting (section_id, weekday, start_time, end_time, first_date, last_date)"
                            " VALUES (%s, %s, %s, %s, %s, %s)",
                            (section_id, weekday, start_time, end_time, first_date, last_date))
        else:
            (section_id,) = row
        cur.execute("INSERT INTO Enrollment (student_id, section_id) VALUES (%s, %s)", (student_id, section_id))
    return section_id, created


def _new_checkin(cur, student_id, log_date, kind):
    # Lock the student row so concurrent submissions for one student run one at a time
    # (keeps the chronological-order check and the streak trigger consistent).
    cur.execute("SELECT student_id FROM Student WHERE student_id = %s FOR UPDATE", (student_id,))
    if cur.fetchone() is None:
        raise ValueError(f"unknown student_id {student_id}")
    cur.execute("INSERT INTO Checkin (student_id, log_date, kind) VALUES (%s, %s, %s)", (student_id, log_date, kind))
    return cur.lastrowid


def insert_morning(conn, student_id, log_date, bed_time, wake_time, latency_min, awakenings, awake_min,
                   quality, sleepiness):
    """Insert a morning diary (Checkin + Morning_Checkin) in one transaction; returns checkin_id.
    log_date is the wake date. A duplicate date raises mysql.connector.IntegrityError; bad values or an
    out-of-order date raise mysql.connector.Error. Nothing is kept on failure. May create an Alert (trigger)."""
    with transaction(conn) as cur:
        checkin_id = _new_checkin(cur, student_id, log_date, "morning")
        cur.execute(
            "INSERT INTO Morning_Checkin (checkin_id, bed_time, wake_time, latency_min, awakenings, awake_min,"
            " quality, sleepiness) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            (checkin_id, bed_time, wake_time, latency_min, awakenings, awake_min, quality, sleepiness))
    return checkin_id


def insert_evening(conn, student_id, log_date, stress, mood, exam_worry, exercise_min=0, nap_min=0,
                   last_meal_time=None, study=()):
    """Insert an evening diary plus its Study_Log rows in one transaction; returns checkin_id.
    study: iterable of (section_id, minutes) for sections the student is enrolled in.
    If any row fails (e.g. a section the student is not enrolled in), the whole diary is rolled back."""
    with transaction(conn) as cur:
        checkin_id = _new_checkin(cur, student_id, log_date, "evening")
        cur.execute(
            "INSERT INTO Evening_Checkin (checkin_id, stress, mood, exam_worry, exercise_min, nap_min, last_meal_time)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (checkin_id, stress, mood, exam_worry, exercise_min, nap_min, last_meal_time))
        for section_id, minutes in study:
            cur.execute("INSERT INTO Study_Log (checkin_id, section_id, minutes) VALUES (%s, %s, %s)",
                        (checkin_id, section_id, minutes))
    return checkin_id


def next_commitment(conn, student_id, on_date):
    """Earliest enrolled class or assessment on the day after `on_date`, or None for a free morning.
    Returns a dict: commitment_at, kind ('class' or assessment_type), section_id, course_code, label."""
    found = rows(conn, "SELECT commitment_at, kind, section_id, course_code, label FROM v_commitment"
                       " WHERE student_id = %s AND commitment_at >= %s + INTERVAL 1 DAY AND commitment_at < %s + INTERVAL 2 DAY"
                       " ORDER BY commitment_at, kind LIMIT 1", (student_id, on_date, on_date))
    return found[0] if found else None


def save_recommendation(conn, student_id, target_night, commitment_at=None, preferred_wake=None):
    """Calculate and store one Bedtime_Recommendation; returns the saved row as a dict.
    Pass commitment_at (from next_commitment) or, on a free morning, preferred_wake.
    Target and chronotype come from the Student row; buffer and wind-down from the SQL functions in 003_routines.sql."""
    if (commitment_at is None) == (preferred_wake is None):
        raise ValueError("pass exactly one of commitment_at or preferred_wake")
    with transaction(conn) as cur:
        cur.execute(
            "INSERT INTO Bedtime_Recommendation (student_id, target_night, commitment_at, wake_at, target_min,"
            " chronotype, buffer_min, winddown_min, suggested_bedtime)"
            " SELECT s.student_id, %s, %s, w.wake_at, s.target_min, s.chronotype, fn_wake_buffer_min(),"
            "  fn_winddown_min(s.chronotype),"
            "  fn_suggest_bedtime(w.wake_at + INTERVAL fn_wake_buffer_min() MINUTE, s.target_min, s.chronotype)"
            " FROM Student s CROSS JOIN (SELECT COALESCE(CAST(%s AS DATETIME) - INTERVAL fn_wake_buffer_min() MINUTE,"
            "  CAST(%s AS DATETIME)) AS wake_at) w"
            " WHERE s.student_id = %s",
            (target_night, commitment_at, commitment_at, preferred_wake, student_id))
        if cur.rowcount != 1:
            raise ValueError(f"unknown student_id {student_id}")
        recommendation_id = cur.lastrowid
    return rows(conn, "SELECT * FROM Bedtime_Recommendation WHERE recommendation_id = %s", (recommendation_id,))[0]
