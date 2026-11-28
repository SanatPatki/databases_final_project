"""Usage: python scripts/seed_simulated.py <dbname>

Loads one simulated Fall 2026 semester (100 students, 12 weeks) into an already-built database and commits.
Writes a summary plus pattern sanity checks to docs/simulation.md.

Generation order (docs/prototype_plan.md, "Data and query plan"):
  1. courses, sections, meetings, assessments, students, enrollments
  2. true night-level behaviour for every student and wake date (bed, wake, latency, caffeine)
  3. diary responses (quality, sleepiness, evening ratings, study) and assessment scores
  4. skipped check-ins (more likely after short nights and around assessments), then mid-semester dropouts
Morning diaries are inserted oldest-first per student so trg_morning_bi accepts them and trg_morning_ai
creates streak alerts exactly as it would for live entries.
"""
import random
import statistics
import sys
import time
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import db  # noqa: E402

SEED = 3200

# ---------------------------------------------------------------- planted effect sizes
# Sources and the realized values each constant produces are in docs/sources.md ("Generator tuning").
# Okano = Okano et al. 2019 (88 MIT students, Fitbit sleep vs. chemistry grades). Where no cited source gives a
# size, the constant is our planning assumption. Minutes are whole minutes; ratings are 1-5 before rounding.

# Q1: score % moves with sleep relative to the student's target (per hour of mean nightly deficit).
# Okano: semester mean sleep vs overall score r = 0.38; week before a quiz r = 0.3-0.4 (3 of 8 quizzes); night
# before an exam: no relation (all rs < 0.20, n.s.). 7.0 is our reading of r = 0.38 as a slope
# (0.38 x ~13-pt score SD / 41-min SD of student means). Applying it to week-to-week changes within a student
# is our planning assumption. Realized: exam-level r = 0.37 (7-night mean), 0.24 (exam morning).
SCORE_PCT_PER_WEEK_DEFICIT_HOUR = 7.0    # mean sleep over the 7 wake dates ending on the exam date
SCORE_PCT_PER_NIGHT_DEFICIT_HOUR = 0.0   # exam-morning night alone: Okano found no relation
SCORE_NOISE_SD = 10.0                    # per-result noise, % points; planning assumption, set so the r above lands near Okano's
WEEK_SLEEP_SHIFT_SD_MIN = 45             # week-to-week time-in-bed swings; gives a 37-min SD of student means (Okano: 41 min)

# Q2: night owls go to bed late and only partly advance bedtime before a pre-9 AM class. Planning assumption.
OWL_EARLY_CLASS_BED_ADVANCE_MIN = 30

# Q3: caffeine after 2 PM on the waking day (incl. after-midnight drinks before bed) lengthens latency.
# CDC "About Sleep" advises avoiding caffeine in the afternoon or evening (direction only); the 2 PM cutoff and
# 12 min per 100 mg are planning assumptions.
LATE_CAFFEINE_LATENCY_MIN_PER_100MG = 12.0
LATE_CAFFEINE_FROM_HOUR = 14

# Q4 (and Q6): weeks with >= 2 assessments. von der Embse et al. 2018 links high-stakes tests to higher test
# anxiety (direction only; their pooled effects are "small to moderate"). All sizes here are planning assumptions.
HEAVY_WEEK_BED_DELAY_MIN = 30            # later bedtime all week
HEAVY_WEEK_IN_BED_CUT_MIN = 40           # earlier alarm all week
HEAVY_WEEK_STRESS = 0.9
HEAVY_WEEK_WORRY = 1.1
CRAMMER_PRE_EXAM_BED_DELAY_MIN = 90      # crammers, on the 3 nights ending on an assessment date
PRE_EXAM_BED_DELAY_MIN = 15              # everyone else, same nights

# Q5: quality lost per hour of that week's bedtime standard deviation.
# Okano: SD of daily sleep duration vs sleep quality r = -0.51 in males, n.s. in females. 0.4 is a planning
# assumption tuned to that: realized r(duration SD, quality) = -0.53 per student, Q5 student-week r = -0.39.
QUALITY_PER_BED_SD_HOUR = 0.4

# Q6: a short night raises that evening's stress and worry. Planning assumption; no cited source gives a size.
STRESS_PER_SHORT_HOUR = 0.45             # per hour below target on the same wake date
WORRY_PER_SHORT_HOUR = 0.25

# Missing data: per check-in skip probability, then a separate dropout cutoff. Planning assumptions; the
# 10-20% target comes from the proposal.
MISS_BASE = 0.07
MISS_AFTER_SHORT = 0.15                  # the morning/evening of a wake date with < 6 h sleep
MISS_NEAR_EXAM = 0.06                    # within a day of an assessment
DROPOUT_STUDENTS = 8
DROPOUT_DAY_RANGE = (35, 69)             # cutoff falls in weeks 6-10; nothing is logged on/after it

# ---------------------------------------------------------------- calendar and population

SEMESTER = "Fall 2026"                   # matches scripts/demo_fixture.py
SEM_START = date(2026, 9, 7)             # Monday
WEEKS = 12
DAYS = [SEM_START + timedelta(i) for i in range(WEEKS * 7)]
SEM_END = DAYS[-1]                       # Sunday 2026-11-29
DOB_RANGE = (date(2002, 11, 30), date(2008, 9, 7))  # 18 at the start, at most 23 at the end

# bed = usual bedtime in minutes after the preceding noon (675 = 11:15 PM); targets satisfy the 18+ guideline (>= 420).
ARCHETYPES = {
    "steady":    dict(n=35, chronotype="neutral",   bed=675, bed_sd=25, in_bed_extra=15,  drink_p=0.6,  late_p=0.20, targets=(450, 480, 510)),
    "crammer":   dict(n=25, chronotype="neutral",   bed=720, bed_sd=45, in_bed_extra=-20, drink_p=0.85, late_p=0.40, targets=(450, 480)),
    "night_owl": dict(n=25, chronotype="night_owl", bed=795, bed_sd=40, in_bed_extra=0,   drink_p=0.75, late_p=0.35, targets=(450, 480)),
    "early":     dict(n=15, chronotype="early",     bed=615, bed_sd=20, in_bed_extra=10,  drink_p=0.4,  late_p=0.15, targets=(480, 510)),
}

COURSES = [
    ("CS 2500", "Fundamentals of Computer Science 1"), ("CS 2510", "Fundamentals of Computer Science 2"),
    ("CS 2800", "Logic and Computation"), ("CS 3000", "Algorithms and Data"), ("CS 3200", "Database Design"),
    ("CS 3500", "Object-Oriented Design"), ("CS 3650", "Computer Systems"), ("CS 4400", "Programming Languages"),
    ("DS 2000", "Programming with Data"), ("DS 3000", "Foundations of Data Science"),
    ("MATH 1341", "Calculus 1"), ("MATH 1342", "Calculus 2"), ("MATH 2331", "Linear Algebra"),
    ("MATH 3081", "Probability and Statistics"), ("PHYS 1151", "Physics for Engineering 1"),
    ("PHYS 1155", "Physics for Engineering 2"), ("CHEM 1211", "General Chemistry 1"),
    ("BIOL 1111", "General Biology 1"), ("ECON 1115", "Principles of Macroeconomics"),
    ("ECON 1116", "Principles of Microeconomics"), ("PSYC 1101", "Foundations of Psychology"),
    ("PHIL 1145", "Technology and Human Values"), ("ENGW 1111", "First-Year Writing"),
    ("HIST 1130", "Introduction to the History of the United States"), ("COMM 1112", "Public Speaking"),
]
TWO_SECTION_COURSES = 15
MEETING_PATTERNS = [((1, 3, 5), 65, (540 + 15, 630, 705, 815, 890)),   # MWF: 9:15 10:30 11:45 13:35 14:50
                    ((2, 4), 100, (590, 705, 815, 925))]               # TR: 9:50 11:45 13:35 15:25
EARLY_START_MIN = 480                     # 8:00 AM
EARLY_SECTION_P = 0.2
POINTS = {"exam": 100, "quiz": 20, "project": 50, "presentation": 25}

MORNING_DRINKS = ["Brewed coffee", "Espresso", "Black tea", "Green tea"]
LATE_DRINKS = ["Brewed coffee", "Espresso", "Cola", "Energy drink", "Black tea"]


def clamp(x, lo, hi):
    return max(lo, min(hi, x))


def rating(x):
    return int(clamp(round(x), 1, 5))


def at(d, minutes):
    """Datetime `minutes` after midnight of date d (may roll into the next day)."""
    return datetime(d.year, d.month, d.day) + timedelta(minutes=round(minutes))


# ---------------------------------------------------------------- 1. schedule

def make_schedule(rng):
    sections = []  # dict(course, code, meetings=[(weekday, start, end)], assessments=[...])
    for ci, (code, title) in enumerate(COURSES):
        n_sections = 2 if ci < TWO_SECTION_COURSES else 1
        plan = [("exam", "Exam 1", rng.choice((4, 5, 6))), ("exam", "Exam 2", rng.choice((8, 9, 10))),
                ("exam", "Final exam", rng.choice((11, 12)))]
        if rng.random() < 0.5:
            kind = rng.choice(("quiz", "project", "presentation"))
            plan.append((kind, kind.capitalize(), rng.choice((2, 3, 7))))
        for s in range(n_sections):
            days, length, starts = rng.choice(MEETING_PATTERNS)
            start = EARLY_START_MIN if rng.random() < EARLY_SECTION_P else rng.choice(starts)
            sec = dict(course=ci, code=f"{s + 1:02d}", meetings=[(wd, start, start + length) for wd in days],
                       assessments=[])
            for kind, atitle, week in plan:
                wd = rng.choice(days)
                sec["assessments"].append(dict(kind=kind, title=atitle, points=POINTS[kind],
                                               when=at(SEM_START + timedelta(7 * (week - 1) + wd - 1), start)))
            sections.append(sec)
    return sections


def make_students(rng, sections):
    kinds = [k for k, a in ARCHETYPES.items() for _ in range(a["n"])]
    rng.shuffle(kinds)
    by_course = defaultdict(list)
    for i, sec in enumerate(sections):
        by_course[sec["course"]].append(i)
    students = []
    for i, kind in enumerate(kinds, 1):
        a = ARCHETYPES[kind]
        lat = rng.uniform(8, 20)
        target = rng.choice(a["targets"])
        light = rng.random() < 0.12  # rare caffeine users
        students.append(dict(
            pseudonym=f"sim{i:03d}", kind=kind, chronotype=a["chronotype"], target=target,
            dob=DOB_RANGE[0] + timedelta(rng.randrange((DOB_RANGE[1] - DOB_RANGE[0]).days + 1)),
            sections=[rng.choice(by_course[c]) for c in rng.sample(range(len(COURSES)), 4)],
            bed=a["bed"] + rng.gauss(0, 20), bed_sd=a["bed_sd"], base_lat=lat,
            in_bed=target + lat + 30 + a["in_bed_extra"] + rng.gauss(0, 15),
            drink_p=0.15 if light else a["drink_p"], late_p=0.05 if light else a["late_p"],
            morning_drinks=rng.sample(MORNING_DRINKS, 2), late_drinks=rng.sample(LATE_DRINKS, 2),
            awak_p=rng.uniform(0.1, 0.45), q_offset=rng.gauss(0, 0.3), stress=rng.uniform(1.6, 2.8),
            worry=rng.uniform(1.2, 2.2), ability=rng.gauss(0, 6)))
    return students


# ---------------------------------------------------------------- 2-3. nights, diaries, scores

def simulate(rng, st, sections, mg):
    """Fills st['nights'] (wake date -> dict), st['evenings'], st['drinks'] and st['results']."""
    commit, assess = {}, []  # earliest commitment per date (minutes after midnight); enrolled assessments
    for si in st["sections"]:
        for wd, start, _ in sections[si]["meetings"]:
            for d in DAYS:
                if d.isoweekday() == wd:
                    commit[d] = min(commit.get(d, 24 * 60), start)
        for ai, a in enumerate(sections[si]["assessments"]):
            assess.append((si, ai, a["when"]))
    assess_dates = {w.date() for _, _, w in assess}
    week_load = Counter((w.date() - SEM_START).days // 7 for _, _, w in assess)
    heavy = {w for w, n in week_load.items() if n >= 2}
    st["heavy_weeks"] = heavy
    crammer, owl = st["kind"] == "crammer", st["kind"] == "night_owl"

    chaos = [rng.uniform(0.4, 2.2) for _ in range(WEEKS)]   # some weeks far less regular than others (Q5)
    shift = [rng.gauss(0, WEEK_SLEEP_SHIFT_SD_MIN) for _ in range(WEEKS)]  # week-to-week sleep differences (Q1)
    nights, drinks = {}, []
    for i, d in enumerate(DAYS):
        w = i // 7
        bed = st["bed"] + rng.gauss(0, st["bed_sd"] * chaos[w])
        in_bed = st["in_bed"] + shift[w] + rng.gauss(0, 20)
        if d.weekday() >= 5 and st["kind"] != "early":       # Fri/Sat nights
            bed += 40
            in_bed += 30
        if w in heavy:
            bed += HEAVY_WEEK_BED_DELAY_MIN
            in_bed -= HEAVY_WEEK_IN_BED_CUT_MIN
        if any(d + timedelta(k) in assess_dates for k in range(3)):
            bed += CRAMMER_PRE_EXAM_BED_DELAY_MIN if crammer else PRE_EXAM_BED_DELAY_MIN
        c = commit.get(d)
        if owl and c is not None and c < 9 * 60:
            bed -= OWL_EARLY_CLASS_BED_ADVANCE_MIN
        bed = round(clamp(bed, 510, 990))                    # 8:30 PM .. 4:30 AM, minutes after noon of d-1
        wake = bed - 720 + in_bed                            # minutes after midnight of d
        if c is not None:
            wake = min(wake, c - rng.uniform(30, 70))
        wake = round(clamp(wake, max(270, bed - 720 + 150), 780))
        in_bed_min = wake + 720 - bed

        # Drinks between the previous wake and this bedtime ("day" d-1).
        late_mg = 0.0
        if i > 0:
            prev = d - timedelta(1)
            prev_wake = nights[prev]["wake"]
            if rng.random() < st["drink_p"] and prev_wake + 10 < 13 * 60 + 50:
                for _ in range(rng.choice((1, 1, 2))):
                    t = rng.uniform(prev_wake + 10, min(prev_wake + 240, 13 * 60 + 50))
                    drinks.append((at(prev, t), rng.choice(st["morning_drinks"]), rng.choice((1, 1, 1, 2))))
            if rng.random() < st["late_p"] + (0.15 if w in heavy else 0):
                t = rng.uniform(LATE_CAFFEINE_FROM_HOUR * 60, bed + 720 - 30)  # minutes after midnight of d-1
                name, servings = rng.choice(st["late_drinks"]), rng.choice((1, 1, 1, 1.5))
                drinks.append((at(prev, t), name, servings))
                late_mg += mg[name] * servings

        latency = st["base_lat"] * rng.lognormvariate(0, 0.35) + late_mg / 100 * LATE_CAFFEINE_LATENCY_MIN_PER_100MG
        if d in assess_dates:
            latency += 8
        latency = round(clamp(latency, 1, 120))
        awakenings = sum(rng.random() < st["awak_p"] for _ in range(4))
        awake = sum(rng.randint(2, 12) for _ in range(awakenings))
        awake = min(awake, max(0, in_bed_min - 60 - latency))
        latency = min(latency, in_bed_min - 60 - awake)
        nights[d] = dict(bed=bed, wake=wake, latency=latency, awakenings=awakenings, awake=awake,
                         sleep=in_bed_min - latency - awake, week=w)

    target = st["target"]
    week_sd = {w: statistics.pstdev([n["bed"] for n in nights.values() if n["week"] == w]) for w in range(WEEKS)}
    evenings = {}
    for d, n in nights.items():
        deficit_h = (target - n["sleep"]) / 60
        n["quality"] = rating(4.1 + st["q_offset"] - 0.4 * deficit_h - QUALITY_PER_BED_SD_HOUR * week_sd[n["week"]] / 60
                              - 0.02 * (n["latency"] - 15) + rng.gauss(0, 0.55))
        n["sleepiness"] = rating(2.6 + 0.5 * deficit_h + rng.gauss(0, 0.6))
        short_h = max(0.0, deficit_h)
        soon = [k for k in (1, 2, 3) if d + timedelta(k) in assess_dates]
        heavy_w = n["week"] in heavy
        stress = (st["stress"] + HEAVY_WEEK_STRESS * heavy_w + 0.4 * bool(soon) + STRESS_PER_SHORT_HOUR * short_h
                  + rng.gauss(0, 0.6))
        worry = (st["worry"] + HEAVY_WEEK_WORRY * heavy_w + (0.9 if 1 in soon else 0.5 if soon else 0)
                 + WORRY_PER_SHORT_HOUR * short_h + rng.gauss(0, 0.6))
        study = []
        for si in st["sections"]:
            due = [a["when"].date() for a in sections[si]["assessments"]
                   if 1 <= (a["when"].date() - d).days <= 3]
            if rng.random() < (0.9 if due else 0.45):
                minutes = rng.uniform(20, 120) * (1.6 if due else 1)
                if crammer and any((x - d).days == 1 for x in due):
                    minutes *= 2.5
                study.append((si, round(minutes)))
        early = st["kind"] == "early"
        evenings[d] = dict(
            stress=rating(stress), worry=rating(worry),
            mood=rating(3.6 - 0.35 * (stress - 2.5) - 0.25 * deficit_h + rng.gauss(0, 0.6)),
            exercise=(round(rng.uniform(45, 120)) if early else round(rng.uniform(20, 75)))
            if rng.random() < (0.8 if early else 0.35) else 0,
            nap=round(rng.uniform(20, 90)) if rng.random() < (0.4 if n["sleep"] < 360 else 0.08) else 0,
            meal=at(d, rng.uniform(17 * 60 + 30, (23 * 60 + 50) if owl else (22 * 60 + 30)))
            if rng.random() < 0.9 else None,
            study=study)

    results = []
    for si, ai, when in assess:
        d = when.date()
        week = [nights[d - timedelta(k)]["sleep"] for k in range(7) if d - timedelta(k) in nights]
        pct = (82 + st["ability"] + sections[si]["difficulty"]
               - SCORE_PCT_PER_WEEK_DEFICIT_HOUR * (target - statistics.mean(week)) / 60
               - SCORE_PCT_PER_NIGHT_DEFICIT_HOUR * (target - nights[d]["sleep"]) / 60
               + rng.gauss(0, SCORE_NOISE_SD))
        results.append((si, ai, round(clamp(pct, 5, 100) * sections[si]["assessments"][ai]["points"] / 100, 2)))

    st.update(nights=nights, evenings=evenings, drinks=drinks, results=results, assess_dates=assess_dates)


# ---------------------------------------------------------------- 4. missing data

def drop_checkins(rng, students):
    for st in students:
        near = {d + timedelta(k) for d in st["assess_dates"] for k in (-1, 0, 1)}
        st["morning_days"] = [d for d, n in st["nights"].items()
                              if rng.random() >= MISS_BASE + MISS_AFTER_SHORT * (n["sleep"] < 360)
                              + MISS_NEAR_EXAM * (d in near)]
        st["evening_days"] = [d for d, n in st["nights"].items()
                              if rng.random() >= MISS_BASE + MISS_AFTER_SHORT * (n["sleep"] < 360)
                              + MISS_NEAR_EXAM * (d in near)]
        st["dropout"] = None
    for st in rng.sample(students, DROPOUT_STUDENTS):
        cut = SEM_START + timedelta(rng.randint(*DROPOUT_DAY_RANGE))
        st["dropout"] = cut
        st["morning_days"] = [d for d in st["morning_days"] if d < cut]
        st["evening_days"] = [d for d in st["evening_days"] if d < cut]
        st["drinks"] = [x for x in st["drinks"] if x[0].date() < cut]


# ---------------------------------------------------------------- load

def seed(conn, seed_value=SEED):
    """Generate and insert the semester in one transaction; returns summary stats."""
    rng = random.Random(seed_value)
    cur = conn.cursor()
    cur.execute("SELECT name, beverage_id, caffeine_mg_per_serving FROM Beverage")
    bev = {name: (bid, float(mgv)) for name, bid, mgv in cur.fetchall()}
    mg = {name: v[1] for name, v in bev.items()}

    sections = make_schedule(rng)
    for sec in sections:
        sec["difficulty"] = 0.0
    for ci in range(len(COURSES)):  # one difficulty per course, shared by its sections
        diff = rng.gauss(0, 4)
        for sec in sections:
            if sec["course"] == ci:
                sec["difficulty"] = diff
    students = make_students(rng, sections)
    for st in students:
        simulate(rng, st, sections, mg)
    drop_checkins(rng, students)

    try:
        course_ids = []
        for code, title in COURSES:
            cur.execute("INSERT INTO Course (code, title) VALUES (%s, %s)", (code, title))
            course_ids.append(cur.lastrowid)
        for sec in sections:
            cur.execute("INSERT INTO Section (course_id, semester, section_code) VALUES (%s, %s, %s)",
                        (course_ids[sec["course"]], SEMESTER, sec["code"]))
            sec["id"] = cur.lastrowid
            cur.executemany("INSERT INTO Class_Meeting (section_id, weekday, start_time, end_time, first_date, last_date)"
                            " VALUES (%s, %s, %s, %s, %s, %s)",
                            [(sec["id"], wd, f"{s // 60:02d}:{s % 60:02d}", f"{e // 60:02d}:{e % 60:02d}",
                              SEM_START, SEM_END) for wd, s, e in sec["meetings"]])
            for a in sec["assessments"]:
                cur.execute("INSERT INTO Assessment (section_id, assessment_type, title, starts_at, points_possible)"
                            " VALUES (%s, %s, %s, %s, %s)", (sec["id"], a["kind"], a["title"], a["when"], a["points"]))
                a["id"] = cur.lastrowid
        for st in students:
            cur.execute("INSERT INTO Student (pseudonym, dob, chronotype, target_min, data_source)"
                        " VALUES (%s, %s, %s, %s, 'simulated')", (st["pseudonym"], st["dob"], st["chronotype"], st["target"]))
            st["id"] = cur.lastrowid
        cur.executemany("INSERT INTO Enrollment (student_id, section_id) VALUES (%s, %s)",
                        [(st["id"], sections[si]["id"]) for st in students for si in st["sections"]])
        cur.executemany("INSERT INTO Assessment_Result (assessment_id, student_id, points_earned) VALUES (%s, %s, %s)",
                        [(sections[si]["assessments"][ai]["id"], st["id"], pts)
                         for st in students for si, ai, pts in st["results"]])

        parents = []
        for st in students:
            for d in st["morning_days"]:
                parents.append((st["id"], d, "morning", at(d, st["nights"][d]["wake"] + rng.randint(5, 120))))
            for d in st["evening_days"]:
                parents.append((st["id"], d, "evening", at(d, 20 * 60 + rng.randint(0, 180))))
        cur.executemany("INSERT INTO Checkin (student_id, log_date, kind, submitted_at) VALUES (%s, %s, %s, %s)", parents)
        ids = [st["id"] for st in students]
        cur.execute(f"SELECT checkin_id, student_id, log_date, kind FROM Checkin"
                    f" WHERE student_id BETWEEN {min(ids)} AND {max(ids)}")
        checkin = {(s, d, k): cid for cid, s, d, k in cur.fetchall()}

        mornings, evenings, study, caffeine = [], [], [], []
        for st in students:  # students and their days are already oldest-first
            for d in st["morning_days"]:
                n = st["nights"][d]
                mornings.append((checkin[st["id"], d, "morning"], at(d - timedelta(1), 720 + n["bed"]), at(d, n["wake"]),
                                 n["latency"], n["awakenings"], n["awake"], n["quality"], n["sleepiness"]))
            for d in st["evening_days"]:
                e, cid = st["evenings"][d], checkin[st["id"], d, "evening"]
                evenings.append((cid, e["stress"], e["mood"], e["worry"], e["exercise"], e["nap"], e["meal"]))
                study += [(cid, sections[si]["id"], m) for si, m in e["study"]]
            caffeine += [(st["id"], bev[name][0], when, servings) for when, name, servings in st["drinks"]]
        cur.executemany("INSERT INTO Morning_Checkin (checkin_id, bed_time, wake_time, latency_min, awakenings,"
                        " awake_min, quality, sleepiness) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)", mornings)
        cur.executemany("INSERT INTO Evening_Checkin (checkin_id, stress, mood, exam_worry, exercise_min, nap_min,"
                        " last_meal_time) VALUES (%s, %s, %s, %s, %s, %s, %s)", evenings)
        cur.executemany("INSERT INTO Study_Log (checkin_id, section_id, minutes) VALUES (%s, %s, %s)", study)
        cur.executemany("INSERT INTO Caffeine_Log (student_id, beverage_id, consumed_at, servings) VALUES (%s, %s, %s, %s)",
                        caffeine)
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        cur.close()

    possible = len(students) * len(DAYS) * 2
    skipped_only = sum(len(DAYS) * 2 - len(st["morning_days"]) - len(st["evening_days"])
                       for st in students if st["dropout"] is None)
    return dict(
        seed=seed_value, possible=possible, logged=len(parents),
        missing_rate=1 - len(parents) / possible,
        skip_rate_non_dropouts=skipped_only / (len(DAYS) * 2 * (len(students) - DROPOUT_STUDENTS)),
        archetypes=Counter(st["kind"] for st in students),
        dropouts=sorted((st["dropout"], st["pseudonym"]) for st in students if st["dropout"]),
        sections=len(sections), early_sections=sum(sec["meetings"][0][1] < 9 * 60 for sec in sections))


# ---------------------------------------------------------------- sanity checks (ad hoc, not the official Q1-Q6)

WEEK = "log_date - INTERVAL WEEKDAY(log_date) DAY"


def _rows(conn, sql):
    cur = conn.cursor()
    cur.execute(sql)
    rows = cur.fetchall()
    cur.close()
    return rows


def sanity_checks(conn):
    """List of (query, what, result text, ok)."""
    out = []

    # Q1: within-student score deviation vs 7-night mean sleep and vs exam-morning sleep (hours).
    rows = _rows(conn, """
        SELECT ar.student_id, 100 * ar.points_earned / a.points_possible,
               AVG(n.sleep_min), COUNT(n.checkin_id), MAX(CASE WHEN n.log_date = DATE(a.starts_at) THEN n.sleep_min END)
        FROM Assessment_Result ar
        JOIN Assessment a ON a.assessment_id = ar.assessment_id
        JOIN Student s    ON s.student_id = ar.student_id AND s.data_source = 'simulated'
        LEFT JOIN v_nightly_sleep n ON n.student_id = ar.student_id
             AND n.log_date BETWEEN DATE(a.starts_at) - INTERVAL 6 DAY AND DATE(a.starts_at)
        WHERE a.assessment_type = 'exam'
        GROUP BY ar.result_id, ar.student_id, ar.points_earned, a.points_possible""")
    elig = defaultdict(list)
    for sid, pct, week, n, morning in rows:
        if n >= 4 and morning is not None:
            elig[sid].append((float(pct), float(week) / 60, morning / 60))
    dev, wk, mo, wk_c, mo_c = [], [], [], [], []
    for exams in elig.values():
        if len(exams) >= 2:
            mp, mw, mm = (statistics.mean(e[i] for e in exams) for i in range(3))
            for p, w, m in exams:
                dev.append(p - mp)
                wk.append(w)
                mo.append(m)
                wk_c.append(w - mw)
                mo_c.append(m - mm)
    slope = lambda x: statistics.linear_regression(x, dev).slope  # noqa: E731
    sw, sm, cw, cm = slope(wk), slope(mo), slope(wk_c), slope(mo_c)
    out.append(("Q1", "slope of score − own mean exam % (pct pts per hour of sleep): 7-night mean vs exam morning;"
                " raw sleep, then sleep centred within student",
                f"raw {sw:.2f} vs {sm:.2f}; within {cw:.2f} vs {cm:.2f} ({len(dev)} exams, {sum(len(e) >= 2 for e in elig.values())} students)",
                sw > sm > 0 and cw > cm > 0))

    # Q2: share of student-weeks (>= 4 nights) with mean sleep below target.
    owl_early = {sid for (sid,) in _rows(conn, """
        SELECT DISTINCT s.student_id FROM Student s
        JOIN Enrollment e ON e.student_id = s.student_id
        JOIN Class_Meeting cm ON cm.section_id = e.section_id
        WHERE s.data_source = 'simulated' AND s.chronotype = 'night_owl' AND cm.start_time < '09:00'""")}
    grp = {True: [0, 0], False: [0, 0]}
    for sid, below in _rows(conn, f"""
        SELECT student_id, AVG(sleep_min) < MAX(target_min) FROM v_nightly_sleep
        WHERE data_source = 'simulated' GROUP BY student_id, {WEEK} HAVING COUNT(*) >= 4"""):
        g = grp[sid in owl_early]
        g[0] += below
        g[1] += 1
    ra, rb = grp[True][0] / grp[True][1], grp[False][0] / grp[False][1]
    out.append(("Q2", f"student-weeks below target: night owls with pre-9 AM class ({len(owl_early)} students) vs others",
                f"{ra:.0%} of {grp[True][1]} vs {rb:.0%} of {grp[False][1]}", ra > rb))

    # Q3: latency on late-caffeine nights vs earlier-only nights, paired within students.
    per = defaultdict(lambda: defaultdict(list))
    for sid, lat, n_drinks, n_late in _rows(conn, f"""
        SELECT n.student_id, n.latency_min, COUNT(cl.caffeine_id),
               COALESCE(SUM(cl.consumed_at >= TIMESTAMP(n.log_date - INTERVAL 1 DAY, '{LATE_CAFFEINE_FROM_HOUR}:00')), 0)
        FROM v_nightly_sleep n
        LEFT JOIN Caffeine_Log cl ON cl.student_id = n.student_id
             AND cl.consumed_at >= TIMESTAMP(n.log_date - INTERVAL 1 DAY, '04:00') AND cl.consumed_at < n.bed_time
        WHERE n.data_source = 'simulated'
        GROUP BY n.checkin_id, n.student_id, n.latency_min"""):
        per[sid]["late" if n_late else "early" if n_drinks else "none"].append(lat)
    pairs = [(statistics.mean(c["late"]), statistics.mean(c["early"])) for c in per.values() if c["late"] and c["early"]]
    diff = statistics.mean(a - b for a, b in pairs)
    out.append(("Q3", "mean latency, late-use vs earlier-only nights (paired within students)",
                f"{statistics.mean(a for a, _ in pairs):.1f} vs {statistics.mean(b for _, b in pairs):.1f} min,"
                f" +{diff:.1f} min ({len(pairs)} students; {sum(1 for c in per.values() if c['none'])} also have no-drink nights)",
                diff > 0))

    # Q4: heavy (>= 2 enrolled assessments) vs lighter student-weeks.
    load = {(sid, wk): n for sid, wk, n in _rows(conn, """
        SELECT e.student_id, DATE(a.starts_at) - INTERVAL WEEKDAY(a.starts_at) DAY, COUNT(DISTINCT a.assessment_id)
        FROM Enrollment e JOIN Assessment a ON a.section_id = e.section_id GROUP BY 1, 2""")}
    sleep = _rows(conn, f"SELECT student_id, {WEEK}, AVG(sleep_min) FROM v_nightly_sleep"
                        f" WHERE data_source = 'simulated' GROUP BY 1, 2")
    eve = _rows(conn, f"""SELECT c.student_id, {WEEK.replace('log_date', 'c.log_date')}, AVG(e.stress), AVG(e.exam_worry)
        FROM Checkin c JOIN Evening_Checkin e ON e.checkin_id = c.checkin_id
        JOIN Student s ON s.student_id = c.student_id AND s.data_source = 'simulated' GROUP BY 1, 2""")
    agg = {True: defaultdict(list), False: defaultdict(list)}
    for sid, wk, v in sleep:
        agg[load.get((sid, wk), 0) >= 2]["sleep"].append(float(v))
    for sid, wk, s, w in eve:
        h = load.get((sid, wk), 0) >= 2
        agg[h]["stress"].append(float(s))
        agg[h]["worry"].append(float(w))
    m = {h: {k: statistics.mean(v) for k, v in agg[h].items()} for h in agg}
    out.append(("Q4", "heavy vs lighter weeks: mean sleep (min), stress, exam worry",
                f"{m[True]['sleep']:.0f} vs {m[False]['sleep']:.0f}; {m[True]['stress']:.2f} vs {m[False]['stress']:.2f};"
                f" {m[True]['worry']:.2f} vs {m[False]['worry']:.2f}",
                m[True]["sleep"] < m[False]["sleep"] and m[True]["stress"] > m[False]["stress"]
                and m[True]["worry"] > m[False]["worry"]))

    # Q5: weekly bedtime SD (minutes after the preceding noon) vs weekly mean quality.
    rows = [(float(sd), float(q)) for sd, q in _rows(conn, f"""
        SELECT STDDEV_SAMP(TIMESTAMPDIFF(MINUTE, TIMESTAMP(DATE(bed_time - INTERVAL 12 HOUR), '12:00'), bed_time)),
               AVG(quality)
        FROM v_nightly_sleep WHERE data_source = 'simulated'
        GROUP BY student_id, {WEEK} HAVING COUNT(*) >= 4""")]
    r = statistics.correlation([a for a, _ in rows], [b for _, b in rows])
    rows.sort()
    half = len(rows) // 2
    lo, hi = statistics.mean(q for _, q in rows[:half]), statistics.mean(q for _, q in rows[half:])
    out.append(("Q5", "student-weeks: corr(bedtime SD, mean quality); quality in regular vs irregular half",
                f"r = {r:.2f}; {lo:.2f} vs {hi:.2f} ({len(rows)} weeks)", r < 0 and hi < lo))

    # Q6: students with >= 3 wake dates in some 7-day window with < 6 h sleep and same-date stress or worry >= 4.
    (n6,) = _rows(conn, """
        WITH m AS (SELECT n.student_id, n.log_date FROM v_nightly_sleep n
                   JOIN Checkin c ON c.student_id = n.student_id AND c.log_date = n.log_date AND c.kind = 'evening'
                   JOIN Evening_Checkin e ON e.checkin_id = c.checkin_id
                   WHERE n.data_source = 'simulated' AND n.sleep_min < 360 AND (e.stress >= 4 OR e.exam_worry >= 4))
        SELECT COUNT(DISTINCT student_id) FROM (
          SELECT a.student_id FROM m a JOIN m b ON b.student_id = a.student_id
               AND b.log_date BETWEEN a.log_date - INTERVAL 6 DAY AND a.log_date
          GROUP BY a.student_id, a.log_date HAVING COUNT(*) >= 3) x""")[0]
    out.append(("Q6", "students with >= 3 matched dates in some 7-day window", f"{n6}", n6 >= 3))
    return out


# ---------------------------------------------------------------- report

TABLES = ["Student", "Course", "Section", "Enrollment", "Class_Meeting", "Assessment", "Assessment_Result", "Checkin",
          "Morning_Checkin", "Evening_Checkin", "Study_Log", "Beverage", "Caffeine_Log", "Bedtime_Recommendation",
          "Sleep_Guideline", "Campus_Resource", "Alert_Rule", "Alert"]


def report(conn, stats, checks):
    counts = {t: _rows(conn, f"SELECT COUNT(*) FROM {t}")[0][0] for t in TABLES}
    lines = [
        "# Simulated semester",
        "",
        "Generated by `scripts/seed_simulated.py` (run via `scripts/reset_demo.py`). Patterns built into the generator:",
        "simulated results show that the queries detect planted patterns, not findings about students.",
        "",
        f"- Seed: `{stats['seed']}`; semester {SEMESTER}, {SEM_START} (Mon) to {SEM_END} (Sun), {WEEKS} weeks",
        f"- Archetypes: " + ", ".join(f"{k} {v}" for k, v in sorted(stats["archetypes"].items())),
        f"- Sections: {stats['sections']} ({stats['early_sections']} meet before 9 AM)",
        f"- Check-ins: {stats['logged']} of {stats['possible']} possible (morning + evening per student-date);"
        f" realized missing rate **{stats['missing_rate']:.1%}** (skips alone, non-dropouts:"
        f" {stats['skip_rate_non_dropouts']:.1%})",
        f"- Dropouts: {len(stats['dropouts'])} students stop logging on: "
        + ", ".join(f"{p} {d}" for d, p in stats["dropouts"]),
        "",
        "## Row counts",
        "",
        "| Table | Rows |",
        "|---|---:|",
        *[f"| {t} | {n} |" for t, n in counts.items()],
        "",
        "## Pattern sanity checks",
        "",
        "Ad-hoc SQL in `sanity_checks()` (the official Q1-Q6 queries live in `queries/`).",
        "",
        "| Query | Check | Result | Direction holds |",
        "|---|---|---|---|",
        *[f"| {q} | {what} | {res} | {'yes' if ok else '**NO**'} |" for q, what, res, ok in checks],
        "",
    ]
    return "\n".join(lines), counts


def main(dbname):
    t0 = time.time()
    conn = db.connect(dbname)
    try:
        stats = seed(conn)
        checks = sanity_checks(conn)
        text, _ = report(conn, stats, checks)
    finally:
        conn.close()
    (ROOT / "docs" / "simulation.md").write_text(text)
    print(text)
    print(f"seeded {dbname} in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
