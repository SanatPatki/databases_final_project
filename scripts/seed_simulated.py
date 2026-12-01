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
import analytics  # noqa: E402
import db  # noqa: E402

SEED = 3200

# ---------------------------------------------------------------- planted effect sizes
# Sources and the realized values each constant produces are in docs/sources.md ("Generator tuning").
# Okano = Okano et al. 2019 (88 MIT students, Fitbit sleep vs. chemistry grades); the other studies are named where
# they are used. Where no cited source gives a size, the constant is our planning assumption. Minutes are whole
# minutes; ratings are 1-5 before rounding.

# Q1: score % moves with sleep relative to the student's target (per hour of mean nightly deficit).
# Okano: semester mean sleep vs overall score r = 0.38; week before a quiz r = 0.3-0.4 (3 of 8 quizzes); night
# before an exam: no relation (all rs < 0.20, n.s.). 7.0 is our reading of r = 0.38 as a slope
# (0.38 x ~13-pt score SD / 41-min SD of student means). Applying it to week-to-week changes within a student
# is our planning assumption.
SCORE_PCT_PER_WEEK_DEFICIT_HOUR = 7.0    # mean sleep over the 7 wake dates ending on the exam date
SCORE_PCT_PER_NIGHT_DEFICIT_HOUR = 0.0   # exam-morning night alone: Okano found no relation
SCORE_NOISE_SD = 12.0                    # per-result noise, % points; planning assumption, set so the r above lands near Okano's
WEEK_SLEEP_SHIFT_SD_MIN = 45             # week-to-week time-in-bed swings; gives a 38-min SD of student means (Okano: 41 min)
IN_BED_BUFFER_MIN = -15                  # time in bed beyond target + latency; tuned so mean sleep lands near Okano's 7 h 8 min

# Q2: before a pre-9 AM class everyone goes to bed only a little earlier and loses sleep by waking earlier.
# Yeo et al. 2023 (181 students, actigraphy): before 08:00 classes sleep onset moved 0.38 h (23 min) earlier and
# offset 1.67 h earlier than on non-school days, so nights were 1.16 h shorter. Night owls fall furthest below
# target because their usual bedtime is latest.
EARLY_CLASS_BED_ADVANCE_MIN = 23

# Q3: caffeine after 2 PM on the waking day (incl. after-midnight drinks before bed) disturbs that night.
# Gardiner et al. 2023 meta-analysis: caffeine lengthened sleep onset latency by 9.1 min and wake after sleep onset
# by 11.8 min, and neither was moderated by dose or timing, so both are flat per late-caffeine night. Their model puts
# the cutoff for a cup of coffee 8.8 h before bed, about 2 PM for an 11 PM bedtime.
LATE_CAFFEINE_LATENCY_MIN = 9.1
LATE_CAFFEINE_WASO_MIN = 11.8
LATE_CAFFEINE_FROM_HOUR = 14

# Q4 (and Q6): weeks with >= 2 assessments. Zunhammer et al. 2014 (150 students, before / during / after an exam
# period): time in bed fell by about 0.5 h, bedtime barely moved (23:47 vs 23:50), sleep onset latency rose from
# 19.6 to 24.3 min, PSQ-20 stress rose from about 32 (mean of the two baselines) to 54 of 100 and caffeine from 4.8 to 7.1 cups a week.
# Their exam period is the 3 days around one exam; we apply it to the whole heavy week.
HEAVY_WEEK_BED_DELAY_MIN = 0             # bedtime unchanged
HEAVY_WEEK_IN_BED_CUT_MIN = 30           # earlier alarm all week
HEAVY_WEEK_STRESS = 0.9                  # +22 of 100 PSQ-20 points, rescaled to our 1-5 rating (22 x 4 / 100)
HEAVY_WEEK_LATE_CAFFEINE_X = 1.5         # 7.1 / 4.8 cups a week
PRE_EXAM_LATENCY_MIN = 5                 # 24.3 - 19.6 min, on the 3 nights ending on an assessment date
HEAVY_WEEK_WORRY = 1.1                   # planning assumption; von der Embse et al. 2018 give the direction only
CRAMMER_PRE_EXAM_BED_DELAY_MIN = 90      # planning assumption: crammers, on the 3 nights ending on an assessment date
PRE_EXAM_BED_DELAY_MIN = 0               # everyone else, same nights: Zunhammer found bedtime unchanged

# Q5: quality lost per hour of that week's bedtime standard deviation.
# Okano: SD of daily sleep duration vs sleep quality r = -0.51 in males, n.s. in females. 0.4 is a planning
# assumption tuned to that.
QUALITY_PER_BED_SD_HOUR = 0.4

# Q6: a short night raises that evening's stress and worry. Yap et al. 2022 (98 students, 15 days, EEG sleep):
# each hour of sleep below the student's own average raised next-day stress by 0.11 on a 0-10 scale, which is 0.044
# on our 1-5 rating (0.11 x 4 / 10). Worry has no cited size and stays a planning assumption.
STRESS_PER_SHORT_HOUR = 0.044            # per hour below target on the same wake date
WORRY_PER_SHORT_HOUR = 0.25

# Missing data: per check-in skip probability, then a separate dropout cutoff. The proposal asks for 10-20% missing.
# Wrzus & Neubauer 2023 (EMA meta-analysis) found 79% average compliance, so we aim at the top of that range.
# Zunhammer et al. 2014 lost 15% of students between the start and the end of a semester, hence 15 dropouts.
MISS_BASE = 0.09
MISS_AFTER_SHORT = 0.15                  # the morning/evening of a wake date with < 6 h sleep
MISS_NEAR_EXAM = 0.06                    # within a day of an assessment
DROPOUT_STUDENTS = 15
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
            in_bed=target + lat + IN_BED_BUFFER_MIN + a["in_bed_extra"] + rng.gauss(0, 15),
            drink_p=0.15 if light else a["drink_p"], late_p=0.05 if light else a["late_p"],
            morning_drinks=rng.sample(MORNING_DRINKS, 2), late_drinks=rng.sample(LATE_DRINKS, 2),
            awak_p=rng.uniform(0.1, 0.45), q_offset=rng.gauss(0, 0.3), stress=rng.uniform(1.6, 2.8),
            worry=rng.uniform(1.2, 2.2), ability=rng.gauss(0, 6)))
    return students


# ---------------------------------------------------------------- 2-3. nights, diaries, scores

def simulate(rng, st, sections):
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
        pre_exam = any(d + timedelta(k) in assess_dates for k in range(3))
        if pre_exam:
            bed += CRAMMER_PRE_EXAM_BED_DELAY_MIN if crammer else PRE_EXAM_BED_DELAY_MIN
        c = commit.get(d)
        if c is not None and c < 9 * 60:
            bed -= EARLY_CLASS_BED_ADVANCE_MIN
        bed = round(clamp(bed, 510, 990))                    # 8:30 PM .. 4:30 AM, minutes after noon of d-1
        wake = bed - 720 + in_bed                            # minutes after midnight of d
        if c is not None:
            wake = min(wake, c - rng.uniform(30, 70))
        wake = round(clamp(wake, max(270, bed - 720 + 150), 780))
        in_bed_min = wake + 720 - bed

        # Drinks between the previous wake and this bedtime ("day" d-1).
        late = False
        if i > 0:
            prev = d - timedelta(1)
            prev_wake = nights[prev]["wake"]
            if rng.random() < st["drink_p"] and prev_wake + 10 < 13 * 60 + 50:
                for _ in range(rng.choice((1, 1, 2))):
                    t = rng.uniform(prev_wake + 10, min(prev_wake + 240, 13 * 60 + 50))
                    drinks.append((at(prev, t), rng.choice(st["morning_drinks"]), rng.choice((1, 1, 1, 2))))
            if rng.random() < st["late_p"] * (HEAVY_WEEK_LATE_CAFFEINE_X if w in heavy else 1):
                t = rng.uniform(LATE_CAFFEINE_FROM_HOUR * 60, bed + 720 - 30)  # minutes after midnight of d-1
                name, servings = rng.choice(st["late_drinks"]), rng.choice((1, 1, 1, 1.5))
                drinks.append((at(prev, t), name, servings))
                late = True

        latency = (st["base_lat"] * rng.lognormvariate(0, 0.35) + LATE_CAFFEINE_LATENCY_MIN * late
                   + PRE_EXAM_LATENCY_MIN * pre_exam)
        latency = round(clamp(latency, 1, 120))
        awakenings = sum(rng.random() < st["awak_p"] for _ in range(4)) + late
        awake = sum(rng.randint(2, 12) for _ in range(awakenings)) + round(LATE_CAFFEINE_WASO_MIN * late)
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

        def kept():  # one skip draw per date; called for mornings, then evenings
            return [d for d, n in st["nights"].items()
                    if rng.random() >= MISS_BASE + MISS_AFTER_SHORT * (n["sleep"] < 360) + MISS_NEAR_EXAM * (d in near)]
        st["morning_days"], st["evening_days"] = kept(), kept()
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
    bev = {r["name"]: (r["beverage_id"], float(r["caffeine_mg_per_serving"]))
           for r in db.rows(conn, "SELECT name, beverage_id, caffeine_mg_per_serving FROM Beverage")}

    sections = make_schedule(rng)
    difficulty = [rng.gauss(0, 4) for _ in COURSES]  # one per course, shared by its sections
    for sec in sections:
        sec["difficulty"] = difficulty[sec["course"]]
    students = make_students(rng, sections)
    for st in students:
        simulate(rng, st, sections)
    drop_checkins(rng, students)

    with db.transaction(conn) as cur:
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


# ---------------------------------------------------------------- sanity checks: the official Q1-Q6, default parameters

def sanity_checks(conn):
    """List of (query, result sentence, ok): does each planted pattern show up in queries/q*.sql?"""
    df = {qid: analytics.run(conn, qid) for qid in analytics.QUERIES}
    first = {qid: d.iloc[0] for qid, d in df.items()}
    last = {qid: d.iloc[-1] for qid, d in df.items()}
    ok = {
        "q1": first["q1"].slope_pp_per_hour > last["q1"].slope_pp_per_hour > 0,  # 7-night mean over exam morning
        "q2": first["q2"].pct_below > last["q2"].pct_below,                      # owls with an early class
        "q3": first["q3"].paired_diff_min > 0,                                   # late caffeine, longer latency
        "q4": (first["q4"].mean_sleep_min < last["q4"].mean_sleep_min and first["q4"].mean_stress > last["q4"].mean_stress
               and first["q4"].mean_exam_worry > last["q4"].mean_exam_worry),   # heavy weeks
        "q5": first["q5"].mean_quality > last["q5"].mean_quality,                # regular bedtimes, better quality
        "q6": first["q6"].students_listed > 0,
    }
    return [(qid.upper(), analytics.interpret(qid, df[qid], "simulated"), bool(ok[qid])) for qid in df]


# ---------------------------------------------------------------- report

TABLES = ["Student", "Course", "Section", "Enrollment", "Class_Meeting", "Assessment", "Assessment_Result", "Checkin",
          "Morning_Checkin", "Evening_Checkin", "Study_Log", "Beverage", "Caffeine_Log", "Bedtime_Recommendation",
          "Sleep_Guideline", "Campus_Resource", "Alert_Rule", "Alert"]


def report(conn, stats, checks):
    counts = {t: db.rows(conn, f"SELECT COUNT(*) AS n FROM {t}")[0]["n"] for t in TABLES}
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
        "The official Q1-Q6 queries (`queries/`) with their default parameters, as `sanity_checks()` runs them.",
        "",
        "| Query | Result | Direction holds |",
        "|---|---|---|",
        *[f"| {q} | {res} | {'yes' if ok else '**NO**'} |" for q, res, ok in checks],
        "",
    ]
    return "\n".join(lines)


def main(dbname):
    t0 = time.time()
    conn = db.connect(dbname)
    try:
        stats = seed(conn)
        checks = sanity_checks(conn)
        text = report(conn, stats, checks)
    finally:
        conn.close()
    (ROOT / "docs" / "simulation.md").write_text(text)
    print(text)
    print(f"seeded {dbname} in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
