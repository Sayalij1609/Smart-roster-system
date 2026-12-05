from datetime import date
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
    DraftRosterRequiredError,
    ProcessNotFoundError,
    RosterEntryNotFoundError,
    _has_existing_working_conflict,
    _select_valid_assignment,
    get_eligible_employees,
    validate_roster_entry_eligibility,
)


class RosterEligibilityModuleTests(unittest.TestCase):
    """Comprehensive PostgreSQL-backed test suite for Module 1."""

    def setUp(self) -> None:
        self.conn = engine.connect()
        self.trans = self.conn.begin()
        Session = sessionmaker(autocommit=False, autoflush=False, bind=self.conn)
        self.db = Session()

        # Isolated brands & processes inside rolled-back transaction
        self.brand_id = self.db.execute(
            text(
                "INSERT INTO brands (brand_code, brand_name, status) "
                "VALUES ('BR_TST', 'Test Brand One', 'Active') RETURNING brand_id"
            )
        ).scalar_one()
        self.other_brand_id = self.db.execute(
            text(
                "INSERT INTO brands (brand_code, brand_name, status) "
                "VALUES ('BR_TST2', 'Test Brand Two', 'Active') RETURNING brand_id"
            )
        ).scalar_one()

        self.process_id = self.db.execute(
            text(
                "INSERT INTO processes (brand_id, process_code, process_name, status) "
                "VALUES (:bid, 'PTST1', 'Test Process One', 'Active') RETURNING process_id"
            ),
            {"bid": self.brand_id},
        ).scalar_one()
        self.other_process_id = self.db.execute(
            text(
                "INSERT INTO processes (brand_id, process_code, process_name, status) "
                "VALUES (:bid, 'PTST2', 'Test Process Two', 'Active') RETURNING process_id"
            ),
            {"bid": self.brand_id},
        ).scalar_one()
        self.brand2_process_id = self.db.execute(
            text(
                "INSERT INTO processes (brand_id, process_code, process_name, status) "
                "VALUES (:bid, 'PTST3', 'Test Process Brand Two', 'Active') RETURNING process_id"
            ),
            {"bid": self.other_brand_id},
        ).scalar_one()

        # Operating rules for 2028: Monday-Saturday (1..6) operational, Sunday (0) closed
        for pid in (self.process_id, self.other_process_id, self.brand2_process_id):
            rule_id = self.db.execute(
                text(
                    "INSERT INTO process_rules (process_id, operating_type, effective_from) "
                    "VALUES (:pid, 'Weekly', DATE '2028-01-01') RETURNING rule_id"
                ),
                {"pid": pid},
            ).scalar_one()
            for dow in range(7):
                self.db.execute(
                    text(
                        "INSERT INTO process_day_rules (rule_id, day_of_week, is_operational, minimum_staff) "
                        "VALUES (:rid, :dow, :is_op, :min_staff)"
                    ),
                    {
                        "rid": rule_id,
                        "dow": dow,
                        "is_op": dow != 0,
                        "min_staff": 2 if dow != 0 else 0,
                    },
                )

        # Holiday calendars: Brand 1 (2028-03-08) and Brand 2 (2028-03-09)
        cal_1 = self.db.execute(
            text(
                "INSERT INTO holiday_calendars (calendar_name, status) "
                "VALUES ('Test Calendar 1', 'Active') RETURNING calendar_id"
            )
        ).scalar_one()
        cal_2 = self.db.execute(
            text(
                "INSERT INTO holiday_calendars (calendar_name, status) "
                "VALUES ('Test Calendar 2', 'Active') RETURNING calendar_id"
            )
        ).scalar_one()
        self.db.execute(
            text(
                "INSERT INTO holiday_calendar_brands (calendar_id, brand_id, effective_from) "
                "VALUES (:cid, :bid, DATE '2028-01-01')"
            ),
            {"cid": cal_1, "bid": self.brand_id},
        )
        self.db.execute(
            text(
                "INSERT INTO holiday_calendar_brands (calendar_id, brand_id, effective_from) "
                "VALUES (:cid, :bid, DATE '2028-01-01')"
            ),
            {"cid": cal_2, "bid": self.other_brand_id},
        )
        self.db.execute(
            text(
                "INSERT INTO public_holidays (calendar_id, holiday_name, holiday_date) "
                "VALUES (:cid, 'Brand One Holiday', DATE '2028-03-08')"
            ),
            {"cid": cal_1},
        )
        self.db.execute(
            text(
                "INSERT INTO public_holidays (calendar_id, holiday_name, holiday_date) "
                "VALUES (:cid, 'Brand Two Holiday', DATE '2028-03-09')"
            ),
            {"cid": cal_2},
        )

        # Employees
        self.emp1_id = self.db.execute(
            text(
                "INSERT INTO employees (employee_code, full_name, email, status) "
                "VALUES ('T_EMP1', 'Test Employee One', 't_emp1@example.com', 'Active') "
                "RETURNING employee_id"
            )
        ).scalar_one()
        self.emp2_id = self.db.execute(
            text(
                "INSERT INTO employees (employee_code, full_name, email, status) "
                "VALUES ('T_EMP2', 'Test Employee Two', 't_emp2@example.com', 'Active') "
                "RETURNING employee_id"
            )
        ).scalar_one()

        # Assignments
        self.assign1_id = self.db.execute(
            text(
                "INSERT INTO employee_assignments (employee_id, brand_id, process_id, start_date, end_date, status) "
                "VALUES (:eid, :bid, :pid, DATE '2028-01-01', NULL, 'Active') RETURNING assignment_id"
            ),
            {"eid": self.emp1_id, "bid": self.brand_id, "pid": self.process_id},
        ).scalar_one()
        self.assign1_other_proc_id = self.db.execute(
            text(
                "INSERT INTO employee_assignments (employee_id, brand_id, process_id, start_date, end_date, status) "
                "VALUES (:eid, :bid, :pid, DATE '2028-01-01', NULL, 'Active') RETURNING assignment_id"
            ),
            {"eid": self.emp1_id, "bid": self.brand_id, "pid": self.other_process_id},
        ).scalar_one()
        self.assign2_id = self.db.execute(
            text(
                "INSERT INTO employee_assignments (employee_id, brand_id, process_id, start_date, end_date, status) "
                "VALUES (:eid, :bid, :pid, DATE '2028-01-01', NULL, 'Active') RETURNING assignment_id"
            ),
            {"eid": self.emp2_id, "bid": self.brand_id, "pid": self.process_id},
        ).scalar_one()

        # Availability for emp1: Mon-Fri (1..5) Available, Sat (6) Weekly Off, Sun (0) Weekly Off
        for dow in range(7):
            avail = "Weekly Off" if dow in (0, 6) else "Available"
            self.db.execute(
                text(
                    "INSERT INTO employee_availability (employee_id, day_of_week, availability_type, effective_from) "
                    "VALUES (:eid, :dow, :avail, DATE '2028-01-01')"
                ),
                {"eid": self.emp1_id, "dow": dow, "avail": avail},
            )

        # Draft roster for 2028-03
        self.draft_roster_id = self.db.execute(
            text(
                "INSERT INTO rosters (month, year, version, status, created_by) "
                "VALUES (3, 2028, 1, 'Draft', 'unittest') RETURNING roster_id"
            )
        ).scalar_one()

    def tearDown(self) -> None:
        self.db.close()
        self.trans.rollback()
        self.conn.close()

    def _insert_entry(
        self,
        *,
        roster_id: int | None = None,
        employee_id: int | None = None,
        assignment_id: int | None = None,
        roster_date: date,
        schedule_status: str,
    ) -> int:
        return self.db.execute(
            text(
                "INSERT INTO roster_entries (roster_id, employee_id, assignment_id, roster_date, schedule_status) "
                "VALUES (:rid, :eid, :aid, :rdate, :status) RETURNING entry_id"
            ),
            {
                "rid": roster_id if roster_id is not None else self.draft_roster_id,
                "eid": employee_id if employee_id is not None else self.emp1_id,
                "aid": assignment_id if assignment_id is not None else self.assign1_id,
                "rdate": roster_date,
                "status": schedule_status,
            },
        ).scalar_one()

    @staticmethod
    def _excluded_map(result: dict) -> dict[int, str]:
        return {item["employee_id"]: item["exclusion_reason"] for item in result["excluded_employees"]}

    @staticmethod
    def _eligible_ids(result: dict) -> list[int]:
        return [item["employee_id"] for item in result["eligible_employees"]]

    # =========================================================================
    # Category A: Employee Eligibility Scenarios
    # =========================================================================

    def test_01_employee_eligibility_core_rules(self) -> None:
        # Inactive employee
        inactive_emp = self.db.execute(
            text(
                "INSERT INTO employees (employee_code, full_name, email, status) "
                "VALUES ('T_INACT', 'Inactive Emp', 't_inact@example.com', 'Inactive') RETURNING employee_id"
            )
        ).scalar_one()

        # Unassigned active employee
        unassigned_emp = self.db.execute(
            text(
                "INSERT INTO employees (employee_code, full_name, email, status) "
                "VALUES ('T_UNASS', 'Unassigned Emp', 't_unass@example.com', 'Active') RETURNING employee_id"
            )
        ).scalar_one()

        # Employee with expired assignment
        expired_emp = self.db.execute(
            text(
                "INSERT INTO employees (employee_code, full_name, email, status) "
                "VALUES ('T_EXP', 'Expired Assign Emp', 't_exp@example.com', 'Active') RETURNING employee_id"
            )
        ).scalar_one()
        self.db.execute(
            text(
                "INSERT INTO employee_assignments (employee_id, brand_id, process_id, start_date, end_date, status) "
                "VALUES (:eid, :bid, :pid, DATE '2028-01-01', DATE '2028-02-28', 'Active')"
            ),
            {"eid": expired_emp, "bid": self.brand_id, "pid": self.process_id},
        )

        # Employee with future assignment
        future_emp = self.db.execute(
            text(
                "INSERT INTO employees (employee_code, full_name, email, status) "
                "VALUES ('T_FUT', 'Future Assign Emp', 't_fut@example.com', 'Active') RETURNING employee_id"
            )
        ).scalar_one()
        self.db.execute(
            text(
                "INSERT INTO employee_assignments (employee_id, brand_id, process_id, start_date, end_date, status) "
                "VALUES (:eid, :bid, :pid, DATE '2028-04-01', NULL, 'Active')"
            ),
            {"eid": future_emp, "bid": self.brand_id, "pid": self.process_id},
        )

        # Pending & Rejected leaves for emp1 on 2028-03-06 should NOT block eligibility
        self.db.execute(
            text(
                "INSERT INTO leaves (employee_id, start_date, end_date, leave_type, status) "
                "VALUES (:eid, DATE '2028-03-06', DATE '2028-03-06', 'Sick', 'Pending')"
            ),
            {"eid": self.emp1_id},
        )
        self.db.execute(
            text(
                "INSERT INTO leaves (employee_id, start_date, end_date, leave_type, status) "
                "VALUES (:eid, DATE '2028-03-06', DATE '2028-03-06', 'Casual', 'Rejected')"
            ),
            {"eid": self.emp1_id},
        )

        # Approved comp-off with earned_date on 2028-03-06 and off_date on 2028-03-15 must NOT block 2028-03-06
        self.db.execute(
            text(
                "INSERT INTO comp_offs (employee_id, earned_date, off_date, status) "
                "VALUES (:eid, DATE '2028-03-06', DATE '2028-03-15', 'Approved')"
            ),
            {"eid": self.emp1_id},
        )

        # Monday 2028-03-06: emp1 eligible, emp2 has no availability record
        res = get_eligible_employees(
            self.db, self.process_id, "2028-03-06", roster_id=self.draft_roster_id
        )
        excluded = self._excluded_map(res)

        self.assertTrue(res["process_operational"])
        self.assertEqual(res["required_staff"], 2)
        self.assertIn(self.emp1_id, self._eligible_ids(res))
        self.assertEqual(excluded[inactive_emp], "Employee is inactive")
        self.assertEqual(excluded[unassigned_emp], "Employee is not assigned to this process")
        self.assertEqual(excluded[expired_emp], "Assignment is not valid on this date")
        self.assertEqual(excluded[future_emp], "Assignment is not valid on this date")
        self.assertEqual(excluded[self.emp2_id], "Employee has no availability record")

        # Saturday 2028-03-04: emp1 has Weekly Off
        res_sat = get_eligible_employees(
            self.db, self.process_id, "2028-03-04", roster_id=self.draft_roster_id
        )
        self.assertEqual(self._excluded_map(res_sat)[self.emp1_id], "Employee has a weekly off")

        # Approved leave blocks on 2028-03-10
        self.db.execute(
            text(
                "INSERT INTO leaves (employee_id, start_date, end_date, leave_type, status) "
                "VALUES (:eid, DATE '2028-03-10', DATE '2028-03-10', 'Casual', 'Approved')"
            ),
            {"eid": self.emp1_id},
        )
        res_leave = get_eligible_employees(
            self.db, self.process_id, "2028-03-10", roster_id=self.draft_roster_id
        )
        self.assertEqual(self._excluded_map(res_leave)[self.emp1_id], "Employee is on approved leave")

        # Approved comp-off off_date blocks on 2028-03-15
        res_compoff = get_eligible_employees(
            self.db, self.process_id, "2028-03-15", roster_id=self.draft_roster_id
        )
        self.assertEqual(self._excluded_map(res_compoff)[self.emp1_id], "Employee has an approved comp-off")

    # =========================================================================
    # Category B: Process and Calendar Scenarios
    # =========================================================================

    def test_02_process_rules_and_operating_calendar(self) -> None:
        # Unknown process -> ProcessNotFoundError
        with self.assertRaises(ProcessNotFoundError):
            get_eligible_employees(
                self.db, 9999999, "2028-03-06", roster_id=self.draft_roster_id
            )

        # Closed day (Sunday 2028-03-05 -> is_operational=False)
        res_closed_day = get_eligible_employees(
            self.db, self.process_id, "2028-03-05", roster_id=self.draft_roster_id
        )
        self.assertFalse(res_closed_day["process_operational"])
        self.assertEqual(res_closed_day["required_staff"], 0)
        self.assertEqual(res_closed_day["eligible_count"], 0)
        self.assertEqual(self._excluded_map(res_closed_day)[self.emp1_id], "Process is not operational")

        # Inactive process status
        inactive_proc = self.db.execute(
            text(
                "INSERT INTO processes (brand_id, process_code, process_name, status) "
                "VALUES (:bid, 'PT_INACT', 'Inactive Process', 'Inactive') RETURNING process_id"
            ),
            {"bid": self.brand_id},
        ).scalar_one()
        res_inactive_proc = get_eligible_employees(
            self.db, inactive_proc, "2028-03-06", roster_id=self.draft_roster_id
        )
        self.assertFalse(res_inactive_proc["process_operational"])
        self.assertEqual(res_inactive_proc["eligible_count"], 0)

        # Process without any effective rule
        no_rule_proc = self.db.execute(
            text(
                "INSERT INTO processes (brand_id, process_code, process_name, status) "
                "VALUES (:bid, 'PT_NORULE', 'No Rule Process', 'Active') RETURNING process_id"
            ),
            {"bid": self.brand_id},
        ).scalar_one()
        res_no_rule = get_eligible_employees(
            self.db, no_rule_proc, "2028-03-06", roster_id=self.draft_roster_id
        )
        self.assertFalse(res_no_rule["process_operational"])
        self.assertEqual(res_no_rule["required_staff"], 0)
        self.assertEqual(res_no_rule["eligible_count"], 0)

        # Process with effective rule but missing weekday rule (only weekday 2 configured, checking Monday=1)
        partial_proc = self.db.execute(
            text(
                "INSERT INTO processes (brand_id, process_code, process_name, status) "
                "VALUES (:bid, 'PT_PART', 'Missing Weekday Process', 'Active') RETURNING process_id"
            ),
            {"bid": self.brand_id},
        ).scalar_one()
        partial_rule = self.db.execute(
            text(
                "INSERT INTO process_rules (process_id, operating_type, effective_from) "
                "VALUES (:pid, 'Weekly', DATE '2028-01-01') RETURNING rule_id"
            ),
            {"pid": partial_proc},
        ).scalar_one()
        self.db.execute(
            text(
                "INSERT INTO process_day_rules (rule_id, day_of_week, is_operational, minimum_staff) "
                "VALUES (:rid, 2, TRUE, 3)"
            ),
            {"rid": partial_rule},
        )
        res_missing_dow = get_eligible_employees(
            self.db, partial_proc, "2028-03-06", roster_id=self.draft_roster_id
        )
        self.assertFalse(res_missing_dow["process_operational"])
        self.assertEqual(res_missing_dow["eligible_count"], 0)

        # Multiple effective process rules: bounded March override (2028-03-01..2028-03-31, minimum_staff=7)
        # takes precedence over open-ended base rule (2028-01-01..NULL, minimum_staff=2)
        override_rule = self.db.execute(
            text(
                "INSERT INTO process_rules (process_id, operating_type, effective_from, effective_to) "
                "VALUES (:pid, 'Seasonal', DATE '2028-03-01', DATE '2028-03-31') RETURNING rule_id"
            ),
            {"pid": self.process_id},
        ).scalar_one()
        self.db.execute(
            text(
                "INSERT INTO process_day_rules (rule_id, day_of_week, is_operational, minimum_staff) "
                "VALUES (:rid, 1, TRUE, 7)"
            ),
            {"rid": override_rule},
        )
        res_override = get_eligible_employees(
            self.db, self.process_id, "2028-03-06", roster_id=self.draft_roster_id
        )
        self.assertTrue(res_override["process_operational"])
        self.assertEqual(res_override["required_staff"], 7)

        # Outside override window (2028-04-03 Monday): falls back to base rule (minimum_staff=2)
        april_draft = self.db.execute(
            text(
                "INSERT INTO rosters (month, year, version, status, created_by) "
                "VALUES (4, 2028, 1, 'Draft', 'unittest') RETURNING roster_id"
            )
        ).scalar_one()
        res_base = get_eligible_employees(
            self.db, self.process_id, "2028-04-03", roster_id=april_draft
        )
        self.assertEqual(res_base["required_staff"], 2)

    def test_03_public_holiday_brand_isolation(self) -> None:
        # 2028-03-08 (Wednesday) is a public holiday for Brand 1 (process_id) -> informational only, emp1 remains eligible
        res_b1_hol = get_eligible_employees(
            self.db, self.process_id, "2028-03-08", roster_id=self.draft_roster_id
        )
        self.assertTrue(res_b1_hol["is_public_holiday"])
        self.assertEqual(res_b1_hol["holiday_name"], "Brand One Holiday")
        self.assertIn(self.emp1_id, self._eligible_ids(res_b1_hol))

        # 2028-03-09 (Thursday) is a public holiday ONLY for Brand 2, NOT Brand 1
        res_b1_nonhol = get_eligible_employees(
            self.db, self.process_id, "2028-03-09", roster_id=self.draft_roster_id
        )
        self.assertFalse(res_b1_nonhol["is_public_holiday"])
        self.assertIsNone(res_b1_nonhol["holiday_name"])

        res_b2_hol = get_eligible_employees(
            self.db, self.brand2_process_id, "2028-03-09", roster_id=self.draft_roster_id
        )
        self.assertTrue(res_b2_hol["is_public_holiday"])
        self.assertEqual(res_b2_hol["holiday_name"], "Brand Two Holiday")

    # =========================================================================
    # Category C: Roster Validation, Safety & Draft Allocation Scenarios
    # =========================================================================

    def test_04_validation_mode_without_exclude_entry_id_and_duplicate_working(self) -> None:
        # 1) Validation mode WITHOUT exclude_entry_id succeeds when no Working entry exists
        res_clean = get_eligible_employees(
            self.db,
            self.process_id,
            "2028-03-06",
            roster_id=self.draft_roster_id,
            check_mode="validation",
        )
        self.assertEqual(self._eligible_ids(res_clean), [self.emp1_id])

        # 2) Once a Working entry exists for emp1 (same assignment_id!), calling validation mode
        # WITHOUT exclude_entry_id MUST NOT accept emp1 as eligible again
        entry1_id = self._insert_entry(
            assignment_id=self.assign1_id,
            roster_date=date(2028, 3, 6),
            schedule_status="Working",
        )
        res_no_exclude = get_eligible_employees(
            self.db,
            self.process_id,
            "2028-03-06",
            roster_id=self.draft_roster_id,
            check_mode="validation",
        )
        self.assertEqual(res_no_exclude["eligible_count"], 0)
        self.assertEqual(
            self._excluded_map(res_no_exclude)[self.emp1_id],
            "Employee is already scheduled on this date",
        )

        # Direct unit guard: even if multiple Working entries somehow shared the same assignment_id,
        # _has_existing_working_conflict flags a conflict.
        self.assertTrue(
            _has_existing_working_conflict(
                [
                    {"entry_id": 1, "assignment_id": self.assign1_id},
                    {"entry_id": 2, "assignment_id": self.assign1_id},
                ],
                selected_assignment_id=self.assign1_id,
                check_mode="validation",
                exclude_entry_id=None,
            )
        )

        # 3) validate_roster_entry_eligibility passes exact exclude_entry_id -> valid single Working entry passes
        res_val_ok = validate_roster_entry_eligibility(self.db, entry1_id)
        self.assertTrue(res_val_ok["is_valid"])
        self.assertTrue(res_val_ok["is_eligible"])
        self.assertEqual(res_val_ok["validation_status"], "Eligible")

        # 4) Duplicate Working entry for emp1 on the same date (second assignment) -> conflict detected
        self._insert_entry(
            assignment_id=self.assign1_other_proc_id,
            roster_date=date(2028, 3, 6),
            schedule_status="Working",
        )
        res_val_dup = validate_roster_entry_eligibility(self.db, entry1_id)
        self.assertFalse(res_val_dup["is_valid"])
        self.assertFalse(res_val_dup["is_eligible"])
        self.assertEqual(res_val_dup["validation_status"], "Ineligible")
        self.assertEqual(res_val_dup["exclusion_reason"], "Employee is already scheduled on this date")

    def test_05_weekly_off_valid_and_invalid(self) -> None:
        valid_entry = self._insert_entry(
            roster_date=date(2028, 3, 4), schedule_status="Weekly Off"
        )
        res_valid = validate_roster_entry_eligibility(self.db, valid_entry)
        self.assertTrue(res_valid["is_valid"])
        self.assertFalse(res_valid["is_eligible"])
        self.assertEqual(res_valid["validation_status"], "Non-Working")

        invalid_entry = self._insert_entry(
            roster_date=date(2028, 3, 6), schedule_status="Weekly Off"
        )
        res_invalid = validate_roster_entry_eligibility(self.db, invalid_entry)
        self.assertFalse(res_invalid["is_valid"])
        self.assertFalse(res_invalid["is_eligible"])
        self.assertEqual(res_invalid["validation_status"], "Invalid")

    def test_06_leave_valid_and_invalid(self) -> None:
        self.db.execute(
            text(
                "INSERT INTO leaves (employee_id, start_date, end_date, leave_type, status) "
                "VALUES (:eid, DATE '2028-03-10', DATE '2028-03-10', 'Casual', 'Approved')"
            ),
            {"eid": self.emp1_id},
        )
        self.db.execute(
            text(
                "INSERT INTO leaves (employee_id, start_date, end_date, leave_type, status) "
                "VALUES (:eid, DATE '2028-03-13', DATE '2028-03-13', 'Sick', 'Pending')"
            ),
            {"eid": self.emp1_id},
        )

        valid_entry = self._insert_entry(
            roster_date=date(2028, 3, 10), schedule_status="Leave"
        )
        res_valid = validate_roster_entry_eligibility(self.db, valid_entry)
        self.assertTrue(res_valid["is_valid"])
        self.assertFalse(res_valid["is_eligible"])
        self.assertEqual(res_valid["validation_status"], "Non-Working")

        invalid_entry = self._insert_entry(
            roster_date=date(2028, 3, 13), schedule_status="Leave"
        )
        res_invalid = validate_roster_entry_eligibility(self.db, invalid_entry)
        self.assertFalse(res_invalid["is_valid"])
        self.assertFalse(res_invalid["is_eligible"])
        self.assertEqual(res_invalid["validation_status"], "Invalid")

    def test_07_comp_off_valid_and_invalid(self) -> None:
        self.db.execute(
            text(
                "INSERT INTO comp_offs (employee_id, earned_date, off_date, status) "
                "VALUES (:eid, DATE '2028-03-04', DATE '2028-03-14', 'Approved')"
            ),
            {"eid": self.emp1_id},
        )

        valid_entry = self._insert_entry(
            roster_date=date(2028, 3, 14), schedule_status="Comp-Off"
        )
        res_valid = validate_roster_entry_eligibility(self.db, valid_entry)
        self.assertTrue(res_valid["is_valid"])
        self.assertFalse(res_valid["is_eligible"])
        self.assertEqual(res_valid["validation_status"], "Non-Working")

        invalid_entry = self._insert_entry(
            roster_date=date(2028, 3, 4), schedule_status="Comp-Off"
        )
        res_invalid = validate_roster_entry_eligibility(self.db, invalid_entry)
        self.assertFalse(res_invalid["is_valid"])
        self.assertFalse(res_invalid["is_eligible"])
        self.assertEqual(res_invalid["validation_status"], "Invalid")

    def test_08_public_holiday_off_valid_and_invalid(self) -> None:
        valid_entry = self._insert_entry(
            roster_date=date(2028, 3, 8), schedule_status="Public Holiday Off"
        )
        res_valid = validate_roster_entry_eligibility(self.db, valid_entry)
        self.assertTrue(res_valid["is_valid"])
        self.assertFalse(res_valid["is_eligible"])
        self.assertEqual(res_valid["validation_status"], "Non-Working")

        invalid_entry = self._insert_entry(
            roster_date=date(2028, 3, 9), schedule_status="Public Holiday Off"
        )
        res_invalid = validate_roster_entry_eligibility(self.db, invalid_entry)
        self.assertFalse(res_invalid["is_valid"])
        self.assertFalse(res_invalid["is_eligible"])
        self.assertEqual(res_invalid["validation_status"], "Invalid")

    def test_09_assignment_date_validity_and_employee_mismatch(self) -> None:
        expired_assign_id = self.db.execute(
            text(
                "INSERT INTO employee_assignments (employee_id, brand_id, process_id, start_date, end_date, status) "
                "VALUES (:eid, :bid, :pid, DATE '2028-01-01', DATE '2028-02-28', 'Active') RETURNING assignment_id"
            ),
            {"eid": self.emp1_id, "bid": self.brand_id, "pid": self.process_id},
        ).scalar_one()

        work_expired = self._insert_entry(
            assignment_id=expired_assign_id,
            roster_date=date(2028, 3, 6),
            schedule_status="Working",
        )
        res_work_exp = validate_roster_entry_eligibility(self.db, work_expired)
        self.assertFalse(res_work_exp["is_valid"])
        self.assertEqual(res_work_exp["validation_status"], "Invalid")

        nw_expired = self._insert_entry(
            assignment_id=expired_assign_id,
            roster_date=date(2028, 3, 4),
            schedule_status="Weekly Off",
        )
        res_nw_exp = validate_roster_entry_eligibility(self.db, nw_expired)
        self.assertFalse(res_nw_exp["is_valid"])
        self.assertEqual(res_nw_exp["validation_status"], "Invalid")

        mismatched_entry = self._insert_entry(
            employee_id=self.emp1_id,
            assignment_id=self.assign2_id,
            roster_date=date(2028, 3, 6),
            schedule_status="Working",
        )
        res_mismatch = validate_roster_entry_eligibility(self.db, mismatched_entry)
        self.assertFalse(res_mismatch["is_valid"])
        self.assertEqual(res_mismatch["validation_status"], "Invalid")
        self.assertIn("belongs to employee", res_mismatch["exclusion_reason"])

    def test_10_incorrect_exclude_entry_id(self) -> None:
        other_draft = self.db.execute(
            text(
                "INSERT INTO rosters (month, year, version, status, created_by) "
                "VALUES (3, 2028, 2, 'Draft', 'unittest') RETURNING roster_id"
            )
        ).scalar_one()
        valid_entry = self._insert_entry(
            roster_id=self.draft_roster_id,
            roster_date=date(2028, 3, 6),
            schedule_status="Working",
        )
        other_proc_entry = self._insert_entry(
            roster_id=self.draft_roster_id,
            assignment_id=self.assign1_other_proc_id,
            roster_date=date(2028, 3, 7),
            schedule_status="Working",
        )

        with self.assertRaises(RosterEntryNotFoundError):
            get_eligible_employees(
                self.db,
                self.process_id,
                "2028-03-06",
                roster_id=self.draft_roster_id,
                check_mode="validation",
                exclude_entry_id=9999999,
            )

        for kwargs in (
            {"roster_id": other_draft, "roster_date": "2028-03-06", "exclude_entry_id": valid_entry},
            {"roster_id": self.draft_roster_id, "roster_date": "2028-03-07", "exclude_entry_id": valid_entry},
            {"roster_id": self.draft_roster_id, "roster_date": "2028-03-07", "exclude_entry_id": other_proc_entry},
            {
                "roster_id": self.draft_roster_id,
                "roster_date": "2028-03-06",
                "exclude_entry_id": valid_entry,
                "preferred_assignment_id": self.assign2_id,
            },
        ):
            with self.assertRaises(ValueError):
                get_eligible_employees(
                    self.db, self.process_id, check_mode="validation", **kwargs
                )

    def test_11_draft_only_allocation_and_preferred_assignment(self) -> None:
        r_pub = self.db.execute(
            text(
                "INSERT INTO rosters (month, year, version, status, created_by) "
                "VALUES (3, 2028, 2, 'Published', 'unittest') RETURNING roster_id"
            )
        ).scalar_one()
        r_fin = self.db.execute(
            text(
                "INSERT INTO rosters (month, year, version, status, created_by) "
                "VALUES (3, 2028, 3, 'Finalised', 'unittest') RETURNING roster_id"
            )
        ).scalar_one()

        for blocked_id in (r_pub, r_fin):
            with self.assertRaises(DraftRosterRequiredError):
                get_eligible_employees(
                    self.db,
                    self.process_id,
                    "2028-03-06",
                    roster_id=blocked_id,
                    check_mode="allocation",
                )

        # Month with no Draft roster -> DraftRosterRequiredError
        with self.assertRaises(DraftRosterRequiredError):
            get_eligible_employees(
                self.db, self.process_id, "2028-04-03", check_mode="allocation"
            )

        # Inactive preferred assignment never falls back to assign1_id
        inactive_assign_id = self.db.execute(
            text(
                "INSERT INTO employee_assignments (employee_id, brand_id, process_id, start_date, end_date, status) "
                "VALUES (:eid, :bid, :pid, DATE '2028-01-01', NULL, 'Inactive') RETURNING assignment_id"
            ),
            {"eid": self.emp1_id, "bid": self.brand_id, "pid": self.process_id},
        ).scalar_one()
        sel, err = _select_valid_assignment(
            [
                {"assignment_id": self.assign1_id, "start_date": date(2028, 1, 1), "end_date": None, "status": "Active"},
                {"assignment_id": inactive_assign_id, "start_date": date(2028, 1, 1), "end_date": None, "status": "Inactive"},
            ],
            date(2028, 3, 6),
            preferred_assignment_ids={inactive_assign_id},
        )
        self.assertIsNone(sel)
        self.assertEqual(err, "Requested assignment is inactive")


if __name__ == "__main__":
    unittest.main()
