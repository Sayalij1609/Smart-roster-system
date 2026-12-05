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
    DraftRosterRequiredError,
    RosterNotFoundError,
    allocate_employees_for_date,
)


class RosterAllocationModuleTests(unittest.TestCase):
    """Comprehensive PostgreSQL-backed tests for Module 3 (Global Allocation & Fairness)."""

    def setUp(self) -> None:
        self.conn = engine.connect()
        self.trans = self.conn.begin()
        Session = sessionmaker(autocommit=False, autoflush=False, bind=self.conn)
        self.db = Session()

        # Isolate test environment inside this rolled-back transaction so existing
        # seeded processes/employees in smart_roster_db do not skew global allocation counts.
        self.db.execute(text("UPDATE processes SET status = 'Inactive'"))
        self.db.execute(text("UPDATE employees SET status = 'Inactive'"))
        self.db.execute(text("UPDATE rosters SET status = 'Archived'"))

        self.brand_id = self.db.execute(
            text(
                "INSERT INTO brands (brand_code, brand_name, status) "
                "VALUES ('BR_ALLOC', 'Allocation Test Brand', 'Active') RETURNING brand_id"
            )
        ).scalar_one()

        # Target Draft roster for March 2028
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

    def _create_process(
        self,
        code: str,
        name: str,
        *,
        weekday_staff: dict[int, tuple[bool, int]] | None = None,
        status: str = "Active",
    ) -> int:
        proc_id = self.db.execute(
            text(
                "INSERT INTO processes (brand_id, process_code, process_name, status) "
                "VALUES (:bid, :code, :name, :status) RETURNING process_id"
            ),
            {"bid": self.brand_id, "code": code, "name": name, "status": status},
        ).scalar_one()

        if weekday_staff is not None:
            rule_id = self.db.execute(
                text(
                    "INSERT INTO process_rules (process_id, operating_type, effective_from) "
                    "VALUES (:pid, 'Weekly', DATE '2028-01-01') RETURNING rule_id"
                ),
                {"pid": proc_id},
            ).scalar_one()
            for dow, (is_op, min_staff) in weekday_staff.items():
                self.db.execute(
                    text(
                        "INSERT INTO process_day_rules (rule_id, day_of_week, is_operational, minimum_staff) "
                        "VALUES (:rid, :dow, :is_op, :staff)"
                    ),
                    {"rid": rule_id, "dow": dow, "is_op": is_op, "staff": min_staff},
                )
        return proc_id

    def _create_employee(
        self,
        code: str,
        full_name: str,
        *,
        status: str = "Active",
        available_days: list[int] | None = None,
    ) -> int:
        emp_id = self.db.execute(
            text(
                "INSERT INTO employees (employee_code, full_name, email, status) "
                "VALUES (:code, :name, :email, :status) RETURNING employee_id"
            ),
            {
                "code": code,
                "name": full_name,
                "email": f"{code.lower()}@example.com",
                "status": status,
            },
        ).scalar_one()

        if available_days is not None:
            for dow in range(7):
                avail = "Available" if dow in available_days else "Weekly Off"
                self.db.execute(
                    text(
                        "INSERT INTO employee_availability (employee_id, day_of_week, availability_type, effective_from) "
                        "VALUES (:eid, :dow, :avail, DATE '2028-01-01')"
                    ),
                    {"eid": emp_id, "dow": dow, "avail": avail},
                )
        return emp_id

    def _assign(
        self,
        employee_id: int,
        process_id: int,
        *,
        start_date: date = date(2028, 1, 1),
        end_date: date | None = None,
        status: str = "Active",
    ) -> int:
        return self.db.execute(
            text(
                "INSERT INTO employee_assignments (employee_id, brand_id, process_id, start_date, end_date, status) "
                "VALUES (:eid, :bid, :pid, :start, :end, :status) RETURNING assignment_id"
            ),
            {
                "eid": employee_id,
                "bid": self.brand_id,
                "pid": process_id,
                "start": start_date,
                "end": end_date,
                "status": status,
            },
        ).scalar_one()

    def _add_roster_entry(
        self,
        *,
        roster_id: int,
        employee_id: int,
        assignment_id: int,
        roster_date: date,
        schedule_status: str = "Working",
    ) -> int:
        return self.db.execute(
            text(
                "INSERT INTO roster_entries (roster_id, employee_id, assignment_id, roster_date, schedule_status) "
                "VALUES (:rid, :eid, :aid, :rdate, :status) RETURNING entry_id"
            ),
            {
                "rid": roster_id,
                "eid": employee_id,
                "aid": assignment_id,
                "rdate": roster_date,
                "status": schedule_status,
            },
        ).scalar_one()

    @staticmethod
    def _alloc_map(result: dict) -> dict[int, dict]:
        return {item["process_id"]: item for item in result["allocations"]}

    # =========================================================================
    # Tests 1-4: Basic, No Double Booking, Rahul/Priya Reassignment, Max Card
    # =========================================================================

    def test_01_basic_allocation_when_enough_employees_available(self) -> None:
        # 2028-03-06 is Monday (dow=1)
        proc_a = self._create_process("PA", "Process A", weekday_staff={1: (True, 2)})
        proc_b = self._create_process("PB", "Process B", weekday_staff={1: (True, 1)})
        proc_closed = self._create_process("PCL", "Closed Monday", weekday_staff={1: (False, 0)})

        e1 = self._create_employee("EA1", "Alice", available_days=[1])
        e2 = self._create_employee("EA2", "Bob", available_days=[1])
        e3 = self._create_employee("EA3", "Charlie", available_days=[1])

        a1 = self._assign(e1, proc_a)
        a2 = self._assign(e2, proc_a)
        a3 = self._assign(e3, proc_b)
        self._assign(e1, proc_closed)

        res = allocate_employees_for_date(self.db, "2028-03-06")
        allocs = self._alloc_map(res)

        self.assertEqual(res["roster_id"], self.draft_roster_id)
        self.assertEqual(res["roster_date"], "2028-03-06")
        self.assertNotIn(proc_closed, allocs)
        self.assertEqual(
            res["summary"],
            {
                "total_processes": 2,
                "total_required_staff": 3,
                "total_assigned_staff": 3,
                "total_shortage": 0,
                "unique_employees_assigned": 3,
            },
        )
        self.assertEqual(res["shortages"], [])
        self.assertEqual(
            {(e["employee_id"], e["assignment_id"]) for e in allocs[proc_a]["assigned_employees"]},
            {(e1, a1), (e2, a2)},
        )
        self.assertEqual(
            allocs[proc_b]["assigned_employees"],
            [{"employee_id": e3, "employee_name": "Charlie", "assignment_id": a3}],
        )

    def test_02_one_employee_cannot_be_assigned_to_two_processes(self) -> None:
        proc_a = self._create_process("PA", "Process A", weekday_staff={1: (True, 1)})
        proc_b = self._create_process("PB", "Process B", weekday_staff={1: (True, 1)})

        e1 = self._create_employee("E1", "Single Emp", available_days=[1])
        self._assign(e1, proc_a)
        self._assign(e1, proc_b)

        res = allocate_employees_for_date(self.db, "2028-03-06")
        self.assertEqual(res["summary"]["total_required_staff"], 2)
        self.assertEqual(res["summary"]["total_assigned_staff"], 1)
        self.assertEqual(res["summary"]["total_shortage"], 1)
        self.assertEqual(res["summary"]["unique_employees_assigned"], 1)

        assigned_all = [
            emp["employee_id"]
            for alloc in res["allocations"]
            for emp in alloc["assigned_employees"]
        ]
        self.assertEqual(assigned_all, [e1])

    def test_03_rahul_priya_reassignment_prevents_avoidable_shortage(self) -> None:
        # Prompt's exact scenario:
        # Process A: Required=1, Eligible: Rahul, Priya
        # Process B: Required=1, Eligible: Rahul only
        # Expected: Process A -> Priya, Process B -> Rahul, total_assigned=2, total_shortage=0
        proc_a = self._create_process("PA", "Process A", weekday_staff={1: (True, 1)})
        proc_b = self._create_process("PB", "Process B", weekday_staff={1: (True, 1)})

        rahul = self._create_employee("RAH", "Rahul", available_days=[1])
        priya = self._create_employee("PRI", "Priya", available_days=[1])

        a_rahul = self._assign(rahul, proc_a)
        a_priya = self._assign(priya, proc_a)
        b_rahul = self._assign(rahul, proc_b)
        self.assertNotEqual(a_rahul, b_rahul)

        res = allocate_employees_for_date(self.db, "2028-03-06")
        allocs = self._alloc_map(res)

        self.assertEqual(res["summary"]["total_assigned_staff"], 2)
        self.assertEqual(res["summary"]["total_shortage"], 0)
        self.assertEqual(res["shortages"], [])
        self.assertEqual(
            allocs[proc_a]["assigned_employees"],
            [{"employee_id": priya, "employee_name": "Priya", "assignment_id": a_priya}],
        )
        self.assertEqual(
            allocs[proc_b]["assigned_employees"],
            [{"employee_id": rahul, "employee_name": "Rahul", "assignment_id": b_rahul}],
        )

    def test_04_maximum_cardinality_augmenting_path_across_multiple_processes(self) -> None:
        # Force true augmenting-path reassignment across equal-constrained processes:
        # Process A (pid lower, req=2, eligible=3): E1, E2, E3 (E1 & E2 are fairest -> greedy takes E1, E2)
        # Process B (pid higher, req=2, eligible=3): E1, E2, E4
        # Without augmenting path: B takes E4 and leaves slot 2 unfilled (total=3).
        # With augmenting path: B1 -> E1 -> A0 -> E3 (or E2 -> A1 -> E3), total assigned = 4, shortage = 0!
        proc_a = self._create_process("PA", "Process A", weekday_staff={1: (True, 2)})
        proc_b = self._create_process("PB", "Process B", weekday_staff={1: (True, 2)})

        e1 = self._create_employee("E1", "Emp One", available_days=[1])
        e2 = self._create_employee("E2", "Emp Two", available_days=[1])
        e3 = self._create_employee("E3", "Emp Three", available_days=[1])
        e4 = self._create_employee("E4", "Emp Four", available_days=[1])

        # Give E3 and E4 prior workload so E1 & E2 are ranked ahead of E3 & E4
        self._assign(e1, proc_a)
        self._assign(e2, proc_a)
        a_e3 = self._assign(e3, proc_a)
        self._assign(e1, proc_b)
        self._assign(e2, proc_b)
        b_e4 = self._assign(e4, proc_b)
        self._add_roster_entry(
            roster_id=self.draft_roster_id,
            employee_id=e3,
            assignment_id=a_e3,
            roster_date=date(2028, 3, 1),
        )
        self._add_roster_entry(
            roster_id=self.draft_roster_id,
            employee_id=e4,
            assignment_id=b_e4,
            roster_date=date(2028, 3, 1),
        )

        res = allocate_employees_for_date(self.db, "2028-03-06")
        allocs = self._alloc_map(res)

        self.assertEqual(res["summary"]["total_required_staff"], 4)
        self.assertEqual(res["summary"]["total_assigned_staff"], 4)
        self.assertEqual(res["summary"]["total_shortage"], 0)
        self.assertEqual(res["summary"]["unique_employees_assigned"], 4)
        self.assertEqual(allocs[proc_a]["assigned_staff"], 2)
        self.assertEqual(allocs[proc_b]["assigned_staff"], 2)

    # =========================================================================
    # Test 5: Constrained Process Priority under Insufficient Staffing
    # =========================================================================

    def test_05_constrained_process_priority_on_shortage(self) -> None:
        # Three processes competing for limited shared staff:
        # Proc 1 (pid lowest): req=1, eligible={E1, E2} (len=2)
        # Proc 2 (pid middle): req=1, eligible={E1} (len=1 -> most constrained!)
        # Proc 3 (pid highest): req=1, eligible={E2} (len=1 -> most constrained!)
        # Expect Proc 2 gets E1, Proc 3 gets E2, Proc 1 has shortage=1 (NOT Proc 1 taking E1 and starving Proc 2).
        proc_1 = self._create_process("P1", "Flexible Process", weekday_staff={1: (True, 1)})
        proc_2 = self._create_process("P2", "Constrained A", weekday_staff={1: (True, 1)})
        proc_3 = self._create_process("P3", "Constrained B", weekday_staff={1: (True, 1)})

        e1 = self._create_employee("E1", "Worker 1", available_days=[1])
        e2 = self._create_employee("E2", "Worker 2", available_days=[1])

        self._assign(e1, proc_1)
        self._assign(e2, proc_1)
        self._assign(e1, proc_2)
        self._assign(e2, proc_3)

        res = allocate_employees_for_date(self.db, "2028-03-06")
        allocs = self._alloc_map(res)

        self.assertEqual(res["summary"]["total_required_staff"], 3)
        self.assertEqual(res["summary"]["total_assigned_staff"], 2)
        self.assertEqual(res["summary"]["total_shortage"], 1)
        self.assertEqual(allocs[proc_2]["assigned_staff"], 1)
        self.assertEqual(allocs[proc_3]["assigned_staff"], 1)
        self.assertEqual(allocs[proc_1]["assigned_staff"], 0)
        self.assertEqual(allocs[proc_1]["shortage"], 1)

        # Also test equal eligible count -> higher required_staff wins priority
        proc_low_req = self._create_process("PL", "Low Req", weekday_staff={2: (True, 1)})
        proc_high_req = self._create_process("PH", "High Req", weekday_staff={2: (True, 2)})
        e3 = self._create_employee("E3", "Tue Worker", available_days=[2])
        self._assign(e3, proc_low_req)
        self._assign(e3, proc_high_req)

        # Tuesday 2028-03-07: both have 1 eligible (E3); proc_high_req (req=2) beats proc_low_req (req=1)
        res_tue = allocate_employees_for_date(self.db, "2028-03-07")
        allocs_tue = self._alloc_map(res_tue)
        self.assertEqual(allocs_tue[proc_high_req]["assigned_staff"], 1)
        self.assertEqual(allocs_tue[proc_low_req]["assigned_staff"], 0)

        # Wednesday 2028-03-08: smaller staffing slack (eligible - required) beats fewer raw eligible employees
        # proc_flex has lower process_id & fewer raw eligible (2), but slack = 2 - 1 = 1
        # proc_tight has higher process_id & more raw eligible (3), but zero slack = 3 - 3 = 0
        proc_flex = self._create_process("PFX", "Flexible Slack", weekday_staff={3: (True, 1)})
        proc_tight = self._create_process("PTG", "Tight Slack", weekday_staff={3: (True, 3)})
        w1 = self._create_employee("SW1", "Slack Worker 1", available_days=[3])
        w2 = self._create_employee("SW2", "Slack Worker 2", available_days=[3])
        w3 = self._create_employee("SW3", "Slack Worker 3", available_days=[3])
        self._assign(w1, proc_flex)
        self._assign(w2, proc_flex)
        self._assign(w1, proc_tight)
        self._assign(w2, proc_tight)
        self._assign(w3, proc_tight)

        res_wed = allocate_employees_for_date(self.db, "2028-03-08")
        allocs_wed = self._alloc_map(res_wed)
        self.assertEqual(allocs_wed[proc_tight]["assigned_staff"], 3)
        self.assertEqual(allocs_wed[proc_tight]["shortage"], 0)
        self.assertEqual(allocs_wed[proc_flex]["assigned_staff"], 0)
        self.assertEqual(allocs_wed[proc_flex]["shortage"], 1)

    # =========================================================================
    # Tests 6-8: Fairness Metrics (Monthly, Consecutive, Last Working Date)
    # =========================================================================

    def test_06_monthly_working_day_fairness_and_history_rules(self) -> None:
        proc = self._create_process("PM", "Monthly Fair Proc", weekday_staff={1: (True, 1)})
        proc_aux = self._create_process("PX", "Aux Proc", weekday_staff={})

        e_heavy = self._create_employee("EH", "Heavy Monthly", available_days=[1])
        e_light = self._create_employee("EL", "Light Monthly", available_days=[1])

        a_h = self._assign(e_heavy, proc)
        a_h_aux = self._assign(e_heavy, proc_aux)
        a_l = self._assign(e_light, proc)
        a_l_aux = self._assign(e_light, proc_aux)

        # Give e_heavy 2 distinct Working days in March 2028
        self._add_roster_entry(roster_id=self.draft_roster_id, employee_id=e_heavy, assignment_id=a_h, roster_date=date(2028, 3, 1))
        self._add_roster_entry(roster_id=self.draft_roster_id, employee_id=e_heavy, assignment_id=a_h, roster_date=date(2028, 3, 2))

        # Give e_light 1 Working day duplicated across 2 assignments on 2028-03-01 (must count as 1, not 2!)
        # PLUS non-working Leave/Weekly Off entries (must NOT count!)
        # PLUS future Working entries (> 2028-03-06) in the same Draft roster (must NOT affect 2028-03-06 fairness!)
        self._add_roster_entry(roster_id=self.draft_roster_id, employee_id=e_light, assignment_id=a_l, roster_date=date(2028, 3, 1))
        self._add_roster_entry(roster_id=self.draft_roster_id, employee_id=e_light, assignment_id=a_l_aux, roster_date=date(2028, 3, 1))
        self._add_roster_entry(roster_id=self.draft_roster_id, employee_id=e_light, assignment_id=a_l, roster_date=date(2028, 3, 2), schedule_status="Leave")
        self._add_roster_entry(roster_id=self.draft_roster_id, employee_id=e_light, assignment_id=a_l, roster_date=date(2028, 3, 3), schedule_status="Weekly Off")
        self._add_roster_entry(roster_id=self.draft_roster_id, employee_id=e_light, assignment_id=a_l, roster_date=date(2028, 3, 10))
        self._add_roster_entry(roster_id=self.draft_roster_id, employee_id=e_light, assignment_id=a_l, roster_date=date(2028, 3, 11))

        # Also put fake heavy workload on e_light inside an Archived roster & another Draft v2 -> MUST BE IGNORED
        archived_r = self.db.execute(
            text(
                "INSERT INTO rosters (month, year, version, status, created_by) "
                "VALUES (3, 2028, 9, 'Archived', 'unittest') RETURNING roster_id"
            )
        ).scalar_one()
        other_draft_r = self.db.execute(
            text(
                "INSERT INTO rosters (month, year, version, status, created_by) "
                "VALUES (3, 2028, 2, 'Draft', 'unittest') RETURNING roster_id"
            )
        ).scalar_one()
        for rid in (archived_r, other_draft_r):
            for day in (1, 2, 3, 4, 5):
                self._add_roster_entry(
                    roster_id=rid,
                    employee_id=e_light,
                    assignment_id=a_l,
                    roster_date=date(2028, 3, day),
                )

        # Explicitly target self.draft_roster_id (v1): e_light has 1 monthly day, e_heavy has 2 -> e_light wins!
        res = allocate_employees_for_date(self.db, "2028-03-06", roster_id=self.draft_roster_id)
        assigned = self._alloc_map(res)[proc]["assigned_employees"]
        self.assertEqual([e["employee_id"] for e in assigned], [e_light])

        # Without explicit roster_id, latest Draft (other_draft_r v2) is used where e_light has 5 days and e_heavy has 0 -> e_heavy wins!
        res_v2 = allocate_employees_for_date(self.db, "2028-03-06")
        assigned_v2 = self._alloc_map(res_v2)[proc]["assigned_employees"]
        self.assertEqual([e["employee_id"] for e in assigned_v2], [e_heavy])

    def test_07_consecutive_working_day_fairness(self) -> None:
        # On 2028-03-06 (Monday):
        # Both E_STREAK and E_RESTED have 2 monthly Working days:
        # - E_STREAK worked Mar 4 & Mar 5 (2 consecutive days immediately before Mar 6)
        # - E_RESTED worked Mar 1 & Mar 3 (0 consecutive days immediately before Mar 6; Mar 5 was Weekly Off)
        proc = self._create_process("PC", "Consecutive Fair Proc", weekday_staff={1: (True, 1)})
        e_streak = self._create_employee("ES", "Streak Emp", available_days=[1])
        e_rested = self._create_employee("ER", "Rested Emp", available_days=[1])
        a_s = self._assign(e_streak, proc)
        a_r = self._assign(e_rested, proc)

        self._add_roster_entry(roster_id=self.draft_roster_id, employee_id=e_streak, assignment_id=a_s, roster_date=date(2028, 3, 4))
        self._add_roster_entry(roster_id=self.draft_roster_id, employee_id=e_streak, assignment_id=a_s, roster_date=date(2028, 3, 5))

        self._add_roster_entry(roster_id=self.draft_roster_id, employee_id=e_rested, assignment_id=a_r, roster_date=date(2028, 3, 1))
        self._add_roster_entry(roster_id=self.draft_roster_id, employee_id=e_rested, assignment_id=a_r, roster_date=date(2028, 3, 3))
        self._add_roster_entry(roster_id=self.draft_roster_id, employee_id=e_rested, assignment_id=a_r, roster_date=date(2028, 3, 5), schedule_status="Weekly Off")

        res = allocate_employees_for_date(self.db, "2028-03-06")
        assigned = self._alloc_map(res)[proc]["assigned_employees"]
        self.assertEqual([e["employee_id"] for e in assigned], [e_rested])

    def test_08_last_working_date_tie_breaking_including_previous_month(self) -> None:
        # Allocating 2028-03-06 (Monday): none have March Working days (monthly=0, consecutive=0):
        # - E_NEWER worked 2028-02-28 (Published Feb roster)
        # - E_OLDER worked 2028-02-15 (Published Feb roster)
        # - E_NEVER has NO Working history at all (highest priority!)
        feb_pub = self.db.execute(
            text(
                "INSERT INTO rosters (month, year, version, status, created_by) "
                "VALUES (2, 2028, 1, 'Published', 'unittest') RETURNING roster_id"
            )
        ).scalar_one()

        proc = self._create_process("PL", "Last Date Proc", weekday_staff={1: (True, 2)})
        e_newer = self._create_employee("EN", "Newer Last Date", available_days=[1])
        e_older = self._create_employee("EO", "Older Last Date", available_days=[1])
        e_never = self._create_employee("EV", "Never Worked", available_days=[1])

        a_n = self._assign(e_newer, proc)
        a_o = self._assign(e_older, proc)
        self._assign(e_never, proc)

        self._add_roster_entry(roster_id=feb_pub, employee_id=e_newer, assignment_id=a_n, roster_date=date(2028, 2, 28))
        self._add_roster_entry(roster_id=feb_pub, employee_id=e_older, assignment_id=a_o, roster_date=date(2028, 2, 15))

        res = allocate_employees_for_date(self.db, "2028-03-06")
        assigned_ids = [e["employee_id"] for e in self._alloc_map(res)[proc]["assigned_employees"]]
        # E_NEVER (None) and E_OLDER (2028-02-15) beat E_NEWER (2028-02-28)
        self.assertEqual(assigned_ids, [e_never, e_older])

    # =========================================================================
    # Tests 9-11: Module 1 Exclusions (Already Scheduled, Leave, Comp-Off, Assignments)
    # =========================================================================

    def test_09_employee_already_assigned_elsewhere_on_date_excluded(self) -> None:
        proc_a = self._create_process("PA", "Proc A", weekday_staff={1: (True, 1)})
        proc_aux = self._create_process("PX", "Proc Aux", weekday_staff={})

        e_busy = self._create_employee("EB", "Busy Emp", available_days=[1])
        e_free = self._create_employee("EF", "Free Emp", available_days=[1])

        self._assign(e_busy, proc_a)
        a_busy_aux = self._assign(e_busy, proc_aux)
        a_free = self._assign(e_free, proc_a)

        # e_busy already has a Working entry on 2028-03-06 -> excluded by Module 1
        self._add_roster_entry(
            roster_id=self.draft_roster_id,
            employee_id=e_busy,
            assignment_id=a_busy_aux,
            roster_date=date(2028, 3, 6),
        )

        res = allocate_employees_for_date(self.db, "2028-03-06")
        self.assertEqual(
            self._alloc_map(res)[proc_a]["assigned_employees"],
            [{"employee_id": e_free, "employee_name": "Free Emp", "assignment_id": a_free}],
        )

    def test_10_approved_leave_and_comp_off_exclusions_via_module1(self) -> None:
        proc = self._create_process("PL", "Leave/CompOff Proc", weekday_staff={1: (True, 2)})

        e_leave = self._create_employee("EL", "On Leave", available_days=[1])
        e_compoff = self._create_employee("EC", "On CompOff", available_days=[1])
        e_pending = self._create_employee("EP", "Pending Leave", available_days=[1])

        self._assign(e_leave, proc)
        self._assign(e_compoff, proc)
        a_pending = self._assign(e_pending, proc)

        self.db.execute(
            text(
                "INSERT INTO leaves (employee_id, start_date, end_date, leave_type, status) "
                "VALUES (:eid, DATE '2028-03-06', DATE '2028-03-06', 'Casual', 'Approved')"
            ),
            {"eid": e_leave},
        )
        self.db.execute(
            text(
                "INSERT INTO leaves (employee_id, start_date, end_date, leave_type, status) "
                "VALUES (:eid, DATE '2028-03-06', DATE '2028-03-06', 'Sick', 'Pending')"
            ),
            {"eid": e_pending},
        )
        self.db.execute(
            text(
                "INSERT INTO comp_offs (employee_id, earned_date, off_date, status) "
                "VALUES (:eid, DATE '2028-03-04', DATE '2028-03-06', 'Approved')"
            ),
            {"eid": e_compoff},
        )

        res = allocate_employees_for_date(self.db, "2028-03-06")
        alloc = self._alloc_map(res)[proc]
        self.assertEqual(
            alloc["assigned_employees"],
            [{"employee_id": e_pending, "employee_name": "Pending Leave", "assignment_id": a_pending}],
        )
        self.assertEqual(alloc["shortage"], 1)

    def test_11_invalid_or_inactive_assignments_excluded(self) -> None:
        proc = self._create_process("PI", "Assign Filter Proc", weekday_staff={1: (True, 3)})

        e_inactive_assign = self._create_employee("EIA", "Inactive Assign", available_days=[1])
        e_expired = self._create_employee("EEX", "Expired Assign", available_days=[1])
        e_valid = self._create_employee("EVL", "Valid Assign", available_days=[1])

        self._assign(e_inactive_assign, proc, status="Inactive")
        self._assign(e_expired, proc, end_date=date(2028, 2, 28))
        a_valid = self._assign(e_valid, proc)

        res = allocate_employees_for_date(self.db, "2028-03-06")
        alloc = self._alloc_map(res)[proc]
        self.assertEqual(
            alloc["assigned_employees"],
            [{"employee_id": e_valid, "employee_name": "Valid Assign", "assignment_id": a_valid}],
        )
        self.assertEqual(alloc["shortage"], 2)

    # =========================================================================
    # Tests 12-16: Shortages, No Ops, Determinism, Errors, Read-Only DB Check
    # =========================================================================

    def test_12_insufficient_staffing_reports_accurate_shortages(self) -> None:
        proc_a = self._create_process("PA", "Alpha", weekday_staff={1: (True, 3)})
        proc_b = self._create_process("PB", "Beta", weekday_staff={1: (True, 2)})

        e1 = self._create_employee("E1", "One", available_days=[1])
        e2 = self._create_employee("E2", "Two", available_days=[1])
        self._assign(e1, proc_a)
        self._assign(e2, proc_a)
        self._assign(e1, proc_b)

        res = allocate_employees_for_date(self.db, "2028-03-06")
        self.assertEqual(res["summary"]["total_processes"], 2)
        self.assertEqual(res["summary"]["total_required_staff"], 5)
        self.assertEqual(res["summary"]["total_assigned_staff"], 2)
        self.assertEqual(res["summary"]["total_shortage"], 3)
        self.assertEqual(res["summary"]["unique_employees_assigned"], 2)
        self.assertEqual(len(res["shortages"]), 2)
        self.assertEqual(
            sum(item["shortage"] for item in res["shortages"]),
            res["summary"]["total_shortage"],
        )

    def test_13_no_operational_processes(self) -> None:
        # Sunday (dow=0) closed + Inactive process -> 0 operational processes
        self._create_process("PC", "Closed Sunday", weekday_staff={0: (False, 0), 1: (True, 2)})
        self._create_process("PI", "Inactive Proc", weekday_staff={0: (True, 2)}, status="Inactive")

        res = allocate_employees_for_date(self.db, "2028-03-05")
        self.assertEqual(res["roster_id"], self.draft_roster_id)
        self.assertEqual(
            res["summary"],
            {
                "total_processes": 0,
                "total_required_staff": 0,
                "total_assigned_staff": 0,
                "total_shortage": 0,
                "unique_employees_assigned": 0,
            },
        )
        self.assertEqual(res["allocations"], [])
        self.assertEqual(res["shortages"], [])
        self.assertIn("No operational processes", res["message"])

        # Even with no operational processes, a month without a Draft roster must raise DraftRosterRequiredError
        with self.assertRaises(DraftRosterRequiredError):
            allocate_employees_for_date(self.db, "2028-04-02")

    def test_14_deterministic_results_for_identical_db_state(self) -> None:
        proc_a = self._create_process("PA", "Proc A", weekday_staff={1: (True, 2)})
        proc_b = self._create_process("PB", "Proc B", weekday_staff={1: (True, 1)})
        for idx in range(1, 5):
            emp = self._create_employee(f"DET{idx}", f"Det Emp {idx}", available_days=[1])
            self._assign(emp, proc_a)
            self._assign(emp, proc_b)

        res_first = allocate_employees_for_date(self.db, date(2028, 3, 6))
        res_second = allocate_employees_for_date(self.db, datetime(2028, 3, 6, 8, 0))
        res_third = allocate_employees_for_date(self.db, "2028-03-06")
        self.assertEqual(res_first, res_second)
        self.assertEqual(res_first, res_third)

    def test_15_error_handling_for_invalid_inputs_and_non_draft_roster(self) -> None:
        with self.assertRaises(ValueError):
            allocate_employees_for_date(None, "2028-03-06")  # type: ignore[arg-type]

        for bad_date in ("invalid-date", "2028-02-30", "", None, 20280306):
            with self.assertRaises(ValueError):
                allocate_employees_for_date(self.db, bad_date)  # type: ignore[arg-type]

        with self.assertRaises(RosterNotFoundError):
            allocate_employees_for_date(self.db, "2028-03-06", roster_id=9999999)

        pub_roster = self.db.execute(
            text(
                "INSERT INTO rosters (month, year, version, status, created_by) "
                "VALUES (3, 2028, 2, 'Published', 'unittest') RETURNING roster_id"
            )
        ).scalar_one()
        with self.assertRaises(DraftRosterRequiredError):
            allocate_employees_for_date(self.db, "2028-03-06", roster_id=pub_roster)

        fin_roster = self.db.execute(
            text(
                "INSERT INTO rosters (month, year, version, status, created_by) "
                "VALUES (3, 2028, 3, 'Finalised', 'unittest') RETURNING roster_id"
            )
        ).scalar_one()
        with self.assertRaises(DraftRosterRequiredError):
            allocate_employees_for_date(self.db, "2028-03-06", roster_id=fin_roster)

        arch_roster = self.db.execute(
            text(
                "INSERT INTO rosters (month, year, version, status, created_by) "
                "VALUES (3, 2028, 4, 'Archived', 'unittest') RETURNING roster_id"
            )
        ).scalar_one()
        with self.assertRaises(ValueError):
            allocate_employees_for_date(self.db, "2028-03-06", roster_id=arch_roster)

    def test_16_no_database_records_inserted_or_modified(self) -> None:
        proc = self._create_process("PRO", "Read Only Proc", weekday_staff={1: (True, 1)})
        emp = self._create_employee("ERO", "Read Only Emp", available_days=[1])
        self._assign(emp, proc)

        before_entries = self.db.execute(text("SELECT COUNT(*) FROM roster_entries")).scalar_one()
        before_rosters = self.db.execute(text("SELECT COUNT(*) FROM rosters")).scalar_one()
        before_runs = self.db.execute(text("SELECT COUNT(*) FROM roster_validation_runs")).scalar_one()

        res = allocate_employees_for_date(self.db, "2028-03-06")
        self.assertEqual(res["summary"]["total_assigned_staff"], 1)

        after_entries = self.db.execute(text("SELECT COUNT(*) FROM roster_entries")).scalar_one()
        after_rosters = self.db.execute(text("SELECT COUNT(*) FROM rosters")).scalar_one()
        after_runs = self.db.execute(text("SELECT COUNT(*) FROM roster_validation_runs")).scalar_one()

        self.assertEqual(before_entries, after_entries)
        self.assertEqual(before_rosters, after_rosters)
        self.assertEqual(before_runs, after_runs)


class RosterAllocationLiveSeededTests(unittest.TestCase):
    """Read-only verification against the real seeded smart_roster_db data."""

    def test_17_seeded_database_allocation_on_2027_01_04(self) -> None:
        Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
        db = Session()
        try:
            res = allocate_employees_for_date(db, "2027-01-04")
            self.assertEqual(res["roster_id"], 1)
            self.assertEqual(res["roster_date"], "2027-01-04")
            self.assertEqual(res["summary"]["total_processes"], 1)
            self.assertEqual(res["summary"]["total_required_staff"], 5)
            self.assertEqual(res["summary"]["total_assigned_staff"], 1)
            self.assertEqual(res["summary"]["total_shortage"], 4)
            self.assertEqual(res["summary"]["unique_employees_assigned"], 1)
            self.assertEqual(
                res["allocations"][0]["assigned_employees"],
                [{"employee_id": 1, "employee_name": "Rahul Patil", "assignment_id": 1}],
            )
            self.assertEqual(res["shortages"][0]["shortage"], 4)
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()
