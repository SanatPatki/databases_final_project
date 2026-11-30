"""Rested: run `streamlit run app.py`. Every page runs through this file, which decides what the sidebar offers.

No profile yet: no menu, just Get started. With a profile: the pages used every day first and setup last,
opening on Your classes until there is a class, then on Tonight's plan. Every page is registered on every run so a
page can st.switch_page to any other (Get started -> Your classes after creating a profile).
"""
from datetime import date

import streamlit as st

import db
import ui

ss = st.session_state
conn = db.connect()
student_id = ui.current_student(conn)
home = "profile" if student_id is None else "today" if ui.enrolled(conn, student_id) else "classes"
conn.close()  # before any page runs: an open read snapshot would block DROP DATABASE (reset_demo.py, the tests)
# After Switch profile the sidebar would stay open and empty; collapse it until there is a profile again.
st.set_page_config(layout="wide", initial_sidebar_state="collapsed" if student_id is None else "auto")
st.html(ui.STYLE)  # a .css path: Streamlit wraps it in <style>


def page(name, title, icon):
    return st.Page(f"views/{name}.py", title=title, icon=f":material/{icon}:", default=name == home)


profile = page("profile", "Your profile" if student_id else "Get started", "person")
current = st.navigation({
    "Every day": [page("today", "Tonight's plan", "bedtime"), page("sleep_diary", "Sleep diary", "edit_note")],
    "Explore": [page("insights", "Insights", "insights")],
    "Set up": [page("classes", "Your classes", "calendar_month"), profile],
}, position="sidebar" if student_id else "hidden", expanded=True)

if student_id is None:
    current = profile  # a visitor without a profile can only create one or pick an existing one
else:
    # Lives here, not on a page, so the choice survives switching pages.
    ss.setdefault("demo_date", date.today())
    with st.sidebar.expander("Another day", expanded=ss["demo_date"] != date.today()):
        st.date_input("View another day", key="demo_date", format=ui.DATE_FORMAT,
                      help="Catch up on a day you missed, or look back.")
# The key names the page in the CSS, so each page can ease in when it opens (style.css).
with st.container(key=f"page_{current.title.lower().replace(' ', '_').replace(chr(39), '')}"):
    current.run()
