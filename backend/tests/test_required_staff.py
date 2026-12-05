from datetime import date, datetime
import os
from pathlib import Path
import sys
import unittest

from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
os.chdir(BACKEND_DIR)

from app.database import engine  # noqa: E402
from app.services.roster_service import (  # noqa: E402
    ProcessNotFoundError,
    get_required_staff,
)


class RequiredStaffModuleTests(unittest.TestCase):
    """Automated PostgreSQL-backed tests for Module 2 (Required Staffing Calculation)."""

    def setUp(self) -> None:
        self.conn = engine.connect()
        self.trans = self.conn.begin()
        Session = sessionmaker(autocommit=False, autoflush=False, bind=self.conn)
        self.db = Session()

        self.brand_id = self.db.execute(
            text(
                "INSERT INTO brands (brand_code, brand_name, status) "
                "VALUES ('BR_REQ', 'Req Staff Brand', 'Active') RETURNING brand_id"
            )
        ).scalar_one()
        self.process_id = self.db.execute(
            text(
                "INSERT INTO processes (brand_id, process_code, process_name, status) "
                "VALUES (:bid, 'PREQ1', 'Req Staff Process', 'Active') RETURNING process_id"
            ),
            {"bid": self.brand_id},
        ).scalar_one()

        self.base_rule_id = self.db.execute(
            text(
                "INSERT INTO process_rules (process_id, operating_type, effective_from) "
                "VALUES (:pid, 'Weekly', DATE '2026-01-01') RETURNING rule_id"
            ),
            {"pid": self.process_id},
        ).scalar_one()

        # Sunday=0 closed (0), Monday=1 -> 5, Tuesday=2 -> 6, Wednesday=3 -> 4, ..., Saturday=6 -> 3
        self.day_rules: dict[int, int] = {}
        staff_by_dow = {0: 0, 1: 5, 2: 6, 3: 4, 4: 5, 5: 4, 6: 3}
        for dow, staff in staff_by_dow.items():
            day_rule_id = self.db.execute(
                text(
                    "INSERT INTO process_day_rules (rule_id, day_of_week, is_operational, minimum_staff) "
                    "VALUES (:rid, :dow, :is_op, :staff) RETURNING day_rule_id"
                ),
                {
                    "rid": self.base_rule_id,
                    "dow": dow,
                    "is_op": dow != 0,
                    "staff": staff,
                },
            ).scalar_one()
            self.day_rules[dow] = day_rule_id

    def tearDown(self) -> None:
        self.db.close()
        self.trans.rollback()
        self.conn.close()

    def test_01_active_process_operational_weekday_and_response_structure(self) -> None:
        # 2027-01-04 is Monday (day_of_week=1 -> minimum_staff=5)
        res = get_required_staff(self.db, self.process_id, "2027-01-04")
        self.assertEqual(
            set(res.keys()),
            {
                "process_id",
                "roster_date",
                "rule_id",
                "day_rule_id",
                "process_operational",
                "required_staff",
                "message",
            },
        )
        self.assertEqual(res["process_id"], self.process_id)
        self.assertEqual(res["roster_date"], "2027-01-04")
        self.assertEqual(res["rule_id"], self.base_rule_id)
        self.assertEqual(res["day_rule_id"], self.day_rules[1])
        self.assertTrue(res["process_operational"])
        self.assertEqual(res["required_staff"], 5)

    def test_02_correct_minimum_staff_across_weekdays_and_date_types(self) -> None:
        # Tuesday 2027-01-05 (date object) -> 6
        res_tue = get_required_staff(self.db, self.process_id, date(2027, 1, 5))
        self.assertEqual(res_tue["required_staff"], 6)
        self.assertEqual(res_tue["day_rule_id"], self.day_rules[2])

        # Saturday 2027-01-09 (datetime object) -> 3
        res_sat = get_required_staff(
            self.db, self.process_id, datetime(2027, 1, 9, 9, 30)
        )
        self.assertEqual(res_sat["roster_date"], "2027-01-09")
        self.assertEqual(res_sat["required_staff"], 3)
        self.assertEqual(res_sat["day_rule_id"], self.day_rules[6])

    def test_03_closed_weekday(self) -> None:
        # 2027-01-03 is Sunday (day_of_week=0, is_operational=False)
        res = get_required_staff(self.db, self.process_id, "2027-01-03")
        self.assertEqual(res["rule_id"], self.base_rule_id)
        self.assertEqual(res["day_rule_id"], self.day_rules[0])
        self.assertFalse(res["process_operational"])
        self.assertEqual(res["required_staff"], 0)
        self.assertIn("closed", res["message"].lower())

    def test_04_inactive_process(self) -> None:
        inactive_proc = self.db.execute(
            text(
                "INSERT INTO processes (brand_id, process_code, process_name, status) "
                "VALUES (:bid, 'PREQ_IN', 'Inactive Req Process', 'Inactive') RETURNING process_id"
            ),
            {"bid": self.brand_id},
        ).scalar_one()
        res = get_required_staff(self.db, inactive_proc, "2027-01-04")
        self.assertEqual(res["process_id"], inactive_proc)
        self.assertIsNone(res["rule_id"])
        self.assertIsNone(res["day_rule_id"])
        self.assertFalse(res["process_operational"])
        self.assertEqual(res["required_staff"], 0)
        self.assertIn("not active", res["message"].lower())

    def test_05_unknown_process_id(self) -> None:
        with self.assertRaises(ProcessNotFoundError):
            get_required_staff(self.db, 9999999, "2027-01-04")

    def test_06_no_effective_process_rule(self) -> None:
        no_rule_proc = self.db.execute(
            text(
                "INSERT INTO processes (brand_id, process_code, process_name, status) "
                "VALUES (:bid, 'PREQ_NR', 'No Rule Process', 'Active') RETURNING process_id"
            ),
            {"bid": self.brand_id},
        ).scalar_one()
        res_none = get_required_staff(self.db, no_rule_proc, "2027-01-04")
        self.assertIsNone(res_none["rule_id"])
        self.assertIsNone(res_none["day_rule_id"])
        self.assertFalse(res_none["process_operational"])
        self.assertEqual(res_none["required_staff"], 0)

        # Rule exists only in 2028; query for 2027-01-04 has no effective rule
        self.db.execute(
            text(
                "INSERT INTO process_rules (process_id, operating_type, effective_from, effective_to) "
                "VALUES (:pid, 'Weekly', DATE '2028-01-01', DATE '2028-12-31')"
            ),
            {"pid": no_rule_proc},
        )
        res_outside = get_required_staff(self.db, no_rule_proc, "2027-01-04")
        self.assertIsNone(res_outside["rule_id"])
        self.assertIsNone(res_outside["day_rule_id"])
        self.assertFalse(res_outside["process_operational"])
        self.assertEqual(res_outside["required_staff"], 0)

    def test_07_missing_weekday_rule(self) -> None:
        partial_proc = self.db.execute(
            text(
                "INSERT INTO processes (brand_id, process_code, process_name, status) "
                "VALUES (:bid, 'PREQ_MW', 'Missing Weekday Process', 'Active') RETURNING process_id"
            ),
            {"bid": self.brand_id},
        ).scalar_one()
        partial_rule = self.db.execute(
            text(
                "INSERT INTO process_rules (process_id, operating_type, effective_from) "
                "VALUES (:pid, 'Weekly', DATE '2026-01-01') RETURNING rule_id"
            ),
            {"pid": partial_proc},
        ).scalar_one()
        # Configure only Tuesday (2); Monday (1) is missing
        self.db.execute(
            text(
                "INSERT INTO process_day_rules (rule_id, day_of_week, is_operational, minimum_staff) "
                "VALUES (:rid, 2, TRUE, 8)"
            ),
            {"rid": partial_rule},
        )

        res = get_required_staff(self.db, partial_proc, "2027-01-04")
        self.assertEqual(res["rule_id"], partial_rule)
        self.assertIsNone(res["day_rule_id"])
        self.assertFalse(res["process_operational"])
        self.assertEqual(res["required_staff"], 0)

    def test_08_multiple_effective_rules_and_tie_breaking(self) -> None:
        # Newer bounded rule effective 2027-01-01..2027-01-31 with Monday staff = 9
        jan_rule_id = self.db.execute(
            text(
                "INSERT INTO process_rules (process_id, operating_type, effective_from, effective_to) "
                "VALUES (:pid, 'Seasonal', DATE '2027-01-01', DATE '2027-01-31') RETURNING rule_id"
            ),
            {"pid": self.process_id},
        ).scalar_one()
        jan_mon_day_id = self.db.execute(
            text(
                "INSERT INTO process_day_rules (rule_id, day_of_week, is_operational, minimum_staff) "
                "VALUES (:rid, 1, TRUE, 9) RETURNING day_rule_id"
            ),
            {"rid": jan_rule_id},
        ).scalar_one()

        # Open-ended rule also starting 2027-01-01 -> bounded override takes deterministic precedence
        tie_open_rule_id = self.db.execute(
            text(
                "INSERT INTO process_rules (process_id, operating_type, effective_from, effective_to) "
                "VALUES (:pid, 'Weekly', DATE '2027-01-01', NULL) RETURNING rule_id"
            ),
            {"pid": self.process_id},
        ).scalar_one()
        self.db.execute(
            text(
                "INSERT INTO process_day_rules (rule_id, day_of_week, is_operational, minimum_staff) "
                "VALUES (:rid, 1, TRUE, 12)"
            ),
            {"rid": tie_open_rule_id},
        )

        res_jan = get_required_staff(self.db, self.process_id, "2027-01-04")
        self.assertEqual(res_jan["rule_id"], jan_rule_id)
        self.assertEqual(res_jan["day_rule_id"], jan_mon_day_id)
        self.assertEqual(res_jan["required_staff"], 9)

        # On 2027-02-01 (Monday), jan_rule_id expired; open-ended tie_open_rule_id (effective 2027-01-01) beats base_rule_id (2026-01-01)
        res_feb = get_required_staff(self.db, self.process_id, "2027-02-01")
        self.assertEqual(res_feb["rule_id"], tie_open_rule_id)
        self.assertEqual(res_feb["required_staff"], 12)

    def test_09_sunday_and_monday_weekday_mapping(self) -> None:
        # Verify against real seeded Process 1 in DB (2027-01-03 Sunday -> 0/closed, 2027-01-04 Monday -> 5/open)
        res_sun = get_required_staff(self.db, 1, "2027-01-03")
        self.assertFalse(res_sun["process_operational"])
        self.assertEqual(res_sun["required_staff"], 0)

        res_mon = get_required_staff(self.db, 1, "2027-01-04")
        self.assertTrue(res_mon["process_operational"])
        self.assertEqual(res_mon["required_staff"], 5)

    def test_10_invalid_process_id_and_roster_date(self) -> None:
        with self.assertRaises(ValueError):
            get_required_staff(None, self.process_id, "2027-01-04")  # type: ignore[arg-type]

        for bad_pid in (0, -1, True, False, "1", None):
            with self.assertRaises(ValueError):
                get_required_staff(self.db, bad_pid, "2027-01-04")  # type: ignore[arg-type]

        for bad_date in ("not-a-date", "2027-13-01", "2027-02-30", "", 20270104, None):
            with self.assertRaises(ValueError):
                get_required_staff(self.db, self.process_id, bad_date)  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
