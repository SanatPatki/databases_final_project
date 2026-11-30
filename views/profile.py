"""Rested | Get started / Your profile. Get started asks one question at a time, or continues as an existing profile.
Once signed in, the page edits the profile or switches to another. Sleep targets are checked against Sleep_Guideline
for the student's age."""
from datetime import date

import mysql.connector
import streamlit as st

import db
import ui

ss = st.session_state
conn = db.connect()
today = date.today()
student_id = ss.get("student_id")

QUESTIONS = 4
TAKEN = "That pseudonym is already taken."


def question(n, title, why):
    """Question n of the sign-up form. All four are always in the form, so every answer is sent together and survives
    going back. style.css hides them, and show_question reveals the current one."""
    box = st.container(key=f"question_{n}")
    box.subheader(title, anchor=False)
    box.caption(why)
    return box


def show_question(n, before):
    """Reveal question n and its buttons, moving the way the student is going, and put the cursor in it."""
    shown = [f"question_{n}"] + ["signup_back"] * (n > 1) + [f"signup_{'create' if n == QUESTIONS else 'next'}"]
    st.html("<style>" + ", ".join(f".st-key-{key}.st-key-{key}" for key in shown)
            + f" {{ display: flex; --enter: {-24 if n < before else 24}px; }}</style>")
    # Without this, focus is lost with the question that was just hidden. n is an int, so nothing typed gets in here.
    # The birthday question gets the focus itself: focusing its field would open the calendar over the question.
    st.html(f"""<script>requestAnimationFrame(() => {{
        const box = document.querySelector('.st-key-question_{n}');
        if (!box) return;
        box.tabIndex = -1;
        const field = {n} === 2 ? null : box.querySelector('input:checked, input:not([type=radio])');
        (field || box).focus({{preventScroll: true}});
    }})</script>""", unsafe_allow_javascript=True)


def sign_up():
    before = ss.get("signup_step", 1)
    st.title("Get started")
    st.markdown("Four quick questions, then you'll add your classes.")
    progress = st.container()  # filled once this run's answer has been checked

    with st.form("sign_up"):
        with st.container(gap=None):  # or each hidden question would still leave a gap
            with question(1, "What should we call you?", "Pick a nickname. Rested never needs your real name."):
                pseudonym = ui.pseudonym_input()
            with question(2, "When's your birthday?", "Sleep guidelines depend on your age. Type the date, or pick it "
                                                      "from the calendar."):
                dob = ui.dob_input(conn, today)
            with question(3, "When do you naturally fall asleep?", "Think of a day when nothing gets in the way."):
                chronotype = st.radio("Chronotype", list(ui.CHRONOTYPES), index=1, format_func=ui.CHRONOTYPES.get,
                                      captions=["Asleep early, up early", "Somewhere in the middle",
                                                "Wide awake late at night"], label_visibility="collapsed")
            g = ui.guideline(conn, ui.age_on(dob, today)) if dob else None
            with question(4, "How much sleep do you want each night?",
                          f"The guideline for your age is {ui.band(g)}." if g else "You can change this later."):
                target_min = ui.target_input()
        error = st.container()
        with st.container(horizontal=True):
            # Enter presses a form's first button, which is Next even on the last question, where it's hidden.
            forward = st.form_submit_button("Next", type="primary", key="signup_next")
            create = st.form_submit_button("Create profile", type="primary", key="signup_create")
            back = st.form_submit_button("Back", type="tertiary", key="signup_back")

    step, problem = before, None
    if back:
        step = max(before - 1, 1)
    elif create or (forward and before == QUESTIONS):
        # Check every answer again and go back to the first one with a problem.
        step, problem = next(((n, p) for n, check in (
            (1, lambda: ui.name_problem(pseudonym)),
            (2, lambda: ui.dob_problem(conn, dob, today)),
            (4, lambda: ui.target_problem(conn, dob, target_min, today)),
        ) if (p := check())), (before, None))
        if not problem:
            try:
                ss["student_id"] = db.create_student(conn, pseudonym, dob, chronotype, target_min)
                ss.pop("signup_step", None)
                ui.leave(conn, "views/classes.py")
            except mysql.connector.Error as e:
                problem = ui.explain(e, duplicate=TAKEN)
                step = 1 if e.errno == 1062 else QUESTIONS
    elif forward:
        if before == 1:
            problem = ui.name_problem(pseudonym)
            if not problem and db.rows(conn, "SELECT 1 FROM Student WHERE pseudonym = %s", (pseudonym,)):
                problem = TAKEN
        elif before == 2:
            problem = ui.dob_problem(conn, dob, today)
        step = before if problem else before + 1

    if problem:
        error.error(problem)
    ss["signup_step"] = step
    with progress:
        st.html(f'<div class="signup-progress"><span>Question {step} of {QUESTIONS}</span><div>'
                f'<i style="--from: {100 * before / QUESTIONS}%; width: {100 * step / QUESTIONS}%"></i></div></div>')
    show_question(step, before)

    if existing := ui.profiles(conn):
        with st.container(key="existing"):
            st.markdown("**Already have a profile?**")
            with st.container(horizontal=True, vertical_alignment="center"):
                pick = st.selectbox("Profile", list(existing), format_func=existing.get, label_visibility="collapsed")
                go = st.button("Continue")
        if go:
            ss["student_id"] = pick
            ss.pop("signup_step", None)
            ui.leave(conn, "views/today.py" if ui.enrolled(conn, pick) else "views/classes.py")


def edit():
    st.title("Your profile")
    (student,) = db.rows(conn, "SELECT pseudonym, dob, chronotype, target_min FROM Student WHERE student_id = %s",
                         (student_id,))
    age = ui.age_on(student["dob"], today)
    if g := ui.guideline(conn, age):
        st.caption(f"Age {age}: the guideline is {ui.band(g)} a night ([{g['source_name']}]({g['source_url']})).")

    with st.form("profile", enter_to_submit=False):
        pseudonym = ui.pseudonym_input(student["pseudonym"])
        dob = ui.dob_input(conn, today, student["dob"])
        chronotype = st.selectbox("Chronotype", list(ui.CHRONOTYPES),
                                  list(ui.CHRONOTYPES).index(student["chronotype"]), format_func=ui.CHRONOTYPES.get,
                                  help="When you'd naturally fall asleep if nothing got in the way.")
        target_min = ui.target_input(student["target_min"])
        if st.form_submit_button("Save profile", type="primary"):
            if problem := (ui.name_problem(pseudonym) or ui.dob_problem(conn, dob, today)
                           or ui.target_problem(conn, dob, target_min, today)):
                st.error(problem)
            else:
                try:
                    with db.transaction(conn) as cur:
                        cur.execute("UPDATE Student SET pseudonym = %s, dob = %s, chronotype = %s, target_min = %s"
                                    " WHERE student_id = %s", (pseudonym, dob, chronotype, target_min, student_id))
                    st.success("Profile saved.")
                except mysql.connector.Error as e:
                    st.error(ui.explain(e, duplicate=TAKEN))

    st.divider()
    if st.button(f"Not {student['pseudonym']}? Switch profile"):
        ss["student_id"] = None
        ss.pop("setting_up", None)
        st.query_params.clear()  # or app.py would sign the same student back in from ?student=
        ui.leave(conn)


if student_id is None:
    with st.container(horizontal_alignment="center"), st.container(key="signup", width=560):
        sign_up()
else:
    edit()

conn.close()
