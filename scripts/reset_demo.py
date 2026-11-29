"""Usage: python scripts/reset_demo.py
Drops and rebuilds ONLY the disposable demo database `rested_demo`: schema + reference data,
then the simulated semester, then the demo fixture. The pilot database `rested` is never touched."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import db  # noqa: E402
from scripts import demo_fixture, seed_simulated  # noqa: E402

DEMO_DB = "rested_demo"  # hard-coded on purpose: this script must never reset any other database

if sys.argv[1:] not in ([], [DEMO_DB]):
    sys.exit(f"reset_demo.py only resets {DEMO_DB}")

db.build(DEMO_DB, drop=True)
seed_simulated.main(DEMO_DB)
conn = db.connect(DEMO_DB)
student_id, section_id = demo_fixture.load(conn)
conn.close()
print(f"reset {DEMO_DB}: demo student_id={student_id}, section_id={section_id}")
