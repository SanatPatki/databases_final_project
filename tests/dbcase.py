"""Base class for tests against a real, disposable MySQL database (never `rested` or `rested_demo`)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import db  # noqa: E402


class DatabaseTest(unittest.TestCase):
    """Rebuilds `TEST_DB` from db/*.sql before every test, opens `self.conn`, and drops the database after the class."""
    TEST_DB = None

    @classmethod
    def tearDownClass(cls):
        conn = db.connect("mysql")
        conn.cursor().execute(f"DROP DATABASE IF EXISTS `{cls.TEST_DB}`")
        conn.close()

    def setUp(self):
        db.build(self.TEST_DB, drop=True)
        self.conn = db.connect(self.TEST_DB)

    def tearDown(self):
        self.conn.close()

    def scalar(self, sql, params=()):
        self.conn.commit()  # end any open snapshot so we read the latest committed state
        cur = self.conn.cursor()
        cur.execute(sql, params)
        (value,) = cur.fetchone()
        cur.close()
        return value
