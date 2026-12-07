-- =============================================================================
-- Smart Roster Management System — Full Idempotent PostgreSQL Schema (21 Tables)
-- =============================================================================
-- Compatible with PostgreSQL 14+
-- Safe to run repeatedly on fresh or existing databases.
-- Note: Do not wrap CREATE TABLE statements inside a hardcoded schema prefix so
-- operators can deploy into public or a custom search_path cleanly.

-- 1. Team Pods
CREATE TABLE IF NOT EXISTS pods (
    pod_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    pod_name VARCHAR(100) NOT NULL,
    description TEXT NULL,
    status VARCHAR(20) DEFAULT 'Active'::character varying,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT pods_pod_name_key UNIQUE (pod_name)
);

-- 2. Client Brands
CREATE TABLE IF NOT EXISTS brands (
    brand_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    brand_code VARCHAR(20) NOT NULL,
    brand_name VARCHAR(100) NOT NULL,
    description TEXT NULL,
    status VARCHAR(20) DEFAULT 'Active'::character varying,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT brands_brand_code_key UNIQUE (brand_code),
    CONSTRAINT brands_brand_name_key UNIQUE (brand_name)
);

-- 3. Holiday Calendars
CREATE TABLE IF NOT EXISTS holiday_calendars (
    calendar_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    calendar_name VARCHAR(100) NOT NULL,
    description TEXT NULL,
    status VARCHAR(20) DEFAULT 'Active'::character varying,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT holiday_calendars_calendar_name_key UNIQUE (calendar_name)
);

-- 4. Employees
CREATE TABLE IF NOT EXISTS employees (
    employee_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    employee_code VARCHAR(20) NOT NULL,
    full_name VARCHAR(100) NOT NULL,
    email VARCHAR(150) NULL,
    phone VARCHAR(15) NULL,
    joining_date DATE NULL,
    pod_id INTEGER NULL,
    status VARCHAR(20) DEFAULT 'Active'::character varying,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT employees_email_key UNIQUE (email),
    CONSTRAINT employees_employee_code_key UNIQUE (employee_code),
    CONSTRAINT fk_employee_pod FOREIGN KEY (pod_id) REFERENCES pods(pod_id)
);

-- 5. Processes (Service Queues scoped to Brands)
CREATE TABLE IF NOT EXISTS processes (
    process_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    brand_id INTEGER NOT NULL,
    process_code VARCHAR(20) NOT NULL,
    process_name VARCHAR(100) NOT NULL,
    description TEXT NULL,
    status VARCHAR(20) DEFAULT 'Active'::character varying,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT unique_brand_process_code UNIQUE (brand_id, process_code),
    CONSTRAINT unique_brand_process_name UNIQUE (brand_id, process_name),
    CONSTRAINT unique_process_brand_pair UNIQUE (process_id, brand_id),
    CONSTRAINT fk_process_brand FOREIGN KEY (brand_id) REFERENCES brands(brand_id)
);

-- 6. Public Holidays (per Calendar)
CREATE TABLE IF NOT EXISTS public_holidays (
    holiday_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    calendar_id INTEGER NOT NULL,
    holiday_name VARCHAR(100) NOT NULL,
    holiday_date DATE NOT NULL,
    description TEXT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT unique_calendar_holiday UNIQUE (calendar_id, holiday_date),
    CONSTRAINT fk_holiday_calendar FOREIGN KEY (calendar_id) REFERENCES holiday_calendars(calendar_id)
);

-- 7. Holiday Calendar <-> Brand Effective Links
CREATE TABLE IF NOT EXISTS holiday_calendar_brands (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    calendar_id INTEGER NOT NULL,
    brand_id INTEGER NOT NULL,
    effective_from DATE NOT NULL,
    effective_to DATE NULL,
    CONSTRAINT check_hcb_dates CHECK (effective_to IS NULL OR effective_to >= effective_from),
    CONSTRAINT fk_hcb_brand FOREIGN KEY (brand_id) REFERENCES brands(brand_id),
    CONSTRAINT fk_hcb_calendar FOREIGN KEY (calendar_id) REFERENCES holiday_calendars(calendar_id)
);

-- 8. Employee Assignments (Effective-dated Brand + Process qualification)
CREATE TABLE IF NOT EXISTS employee_assignments (
    assignment_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    employee_id INTEGER NOT NULL,
    brand_id INTEGER NOT NULL,
    process_id INTEGER NOT NULL,
    start_date DATE NOT NULL,
    end_date DATE NULL,
    status VARCHAR(20) DEFAULT 'Active'::character varying,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT check_assignment_dates CHECK (end_date IS NULL OR end_date >= start_date),
    CONSTRAINT fk_assignment_brand FOREIGN KEY (brand_id) REFERENCES brands(brand_id),
    CONSTRAINT fk_assignment_employee FOREIGN KEY (employee_id) REFERENCES employees(employee_id),
    CONSTRAINT fk_assignment_process_brand FOREIGN KEY (process_id, brand_id) REFERENCES processes(process_id, brand_id)
);

-- 9. Employee Weekday Availability & Weekly Off Rules (day_of_week: 0=Sun..6=Sat)
CREATE TABLE IF NOT EXISTS employee_availability (
    availability_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    employee_id INTEGER NOT NULL,
    day_of_week SMALLINT NOT NULL,
    availability_type VARCHAR(30) NOT NULL,
    effective_from DATE NOT NULL,
    effective_to DATE NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT check_availability_dates CHECK (effective_to IS NULL OR effective_to >= effective_from),
    CONSTRAINT check_availability_day CHECK (day_of_week >= 0 AND day_of_week <= 6),
    CONSTRAINT check_availability_type CHECK (availability_type::text = ANY (ARRAY['Available'::character varying, 'Weekly Off'::character varying]::text[])),
    CONSTRAINT fk_availability_employee FOREIGN KEY (employee_id) REFERENCES employees(employee_id)
);

-- 10. Leaves
CREATE TABLE IF NOT EXISTS leaves (
    leave_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    employee_id INTEGER NOT NULL,
    start_date DATE NOT NULL,
    end_date DATE NOT NULL,
    leave_type VARCHAR(30) NOT NULL,
    reason TEXT NULL,
    status VARCHAR(20) DEFAULT 'Pending'::character varying,
    approved_by VARCHAR(100) NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT check_leave_dates CHECK (end_date >= start_date),
    CONSTRAINT check_leave_status CHECK (status::text = ANY (ARRAY['Pending'::character varying, 'Approved'::character varying, 'Rejected'::character varying, 'Cancelled'::character varying]::text[])),
    CONSTRAINT fk_leave_employee FOREIGN KEY (employee_id) REFERENCES employees(employee_id)
);

-- 11. Compensatory Offs
CREATE TABLE IF NOT EXISTS comp_offs (
    comp_off_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    employee_id INTEGER NOT NULL,
    earned_date DATE NOT NULL,
    off_date DATE NULL,
    status VARCHAR(20) DEFAULT 'Pending'::character varying,
    approved_by VARCHAR(100) NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT check_compoff_dates CHECK (off_date IS NULL OR off_date >= earned_date),
    CONSTRAINT check_compoff_status CHECK (status::text = ANY (ARRAY['Pending'::character varying, 'Approved'::character varying, 'Used'::character varying, 'Rejected'::character varying, 'Expired'::character varying]::text[])),
    CONSTRAINT fk_compoff_employee FOREIGN KEY (employee_id) REFERENCES employees(employee_id)
);

-- 12. Process Staffing Rule Headers
CREATE TABLE IF NOT EXISTS process_rules (
    rule_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    process_id INTEGER NOT NULL,
    operating_type VARCHAR(30) DEFAULT 'Weekly'::character varying,
    effective_from DATE NOT NULL,
    effective_to DATE NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT check_rule_dates CHECK (effective_to IS NULL OR effective_to >= effective_from),
    CONSTRAINT fk_rule_process FOREIGN KEY (process_id) REFERENCES processes(process_id)
);

-- 13. Process Staffing Day Rules (day_of_week: 0=Sun..6=Sat)
CREATE TABLE IF NOT EXISTS process_day_rules (
    day_rule_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    rule_id INTEGER NOT NULL,
    day_of_week SMALLINT NOT NULL,
    is_operational BOOLEAN DEFAULT true,
    minimum_staff INTEGER NOT NULL DEFAULT 0,
    CONSTRAINT unique_rule_day UNIQUE (rule_id, day_of_week),
    CONSTRAINT check_closed_day CHECK (is_operational = true OR minimum_staff = 0),
    CONSTRAINT check_day_number CHECK (day_of_week >= 0 AND day_of_week <= 6),
    CONSTRAINT check_minimum_staff CHECK (minimum_staff >= 0),
    CONSTRAINT fk_day_rule FOREIGN KEY (rule_id) REFERENCES process_rules(rule_id)
);

-- 14. Monthly Rosters (Versions & Lifecycle)
CREATE TABLE IF NOT EXISTS rosters (
    roster_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    month SMALLINT NOT NULL,
    year SMALLINT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    status VARCHAR(20) DEFAULT 'Draft'::character varying,
    generated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    created_by VARCHAR(100) NULL,
    CONSTRAINT unique_roster_version UNIQUE (month, year, version),
    CONSTRAINT check_roster_month CHECK (month >= 1 AND month <= 12),
    CONSTRAINT check_roster_year CHECK (year >= 2000 AND year <= 2100),
    CONSTRAINT check_roster_version CHECK (version >= 1),
    CONSTRAINT check_roster_status CHECK (status::text = ANY (ARRAY['Draft'::character varying, 'Pending Pod Approval'::character varying, 'Pending Ops Approval'::character varying, 'Approved'::character varying, 'Published'::character varying, 'Finalised'::character varying, 'Archived'::character varying]::text[]))
);

-- 15. Roster Shift Entries
CREATE TABLE IF NOT EXISTS roster_entries (
    entry_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    roster_id INTEGER NOT NULL,
    employee_id INTEGER NOT NULL,
    assignment_id INTEGER NOT NULL,
    roster_date DATE NOT NULL,
    schedule_status VARCHAR(30) NOT NULL,
    shift_start TIME NULL,
    shift_end TIME NULL,
    is_manual_change BOOLEAN DEFAULT false,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT unique_roster_assignment_date UNIQUE (roster_id, assignment_id, roster_date),
    CONSTRAINT check_schedule_status CHECK (schedule_status::text = ANY (ARRAY['Working'::character varying, 'Weekly Off'::character varying, 'Leave'::character varying, 'Comp-Off'::character varying, 'Public Holiday Off'::character varying]::text[])),
    CONSTRAINT check_shift_time CHECK (shift_start IS NULL OR shift_end IS NULL OR shift_end > shift_start),
    CONSTRAINT fk_entry_assignment FOREIGN KEY (assignment_id) REFERENCES employee_assignments(assignment_id),
    CONSTRAINT fk_entry_employee FOREIGN KEY (employee_id) REFERENCES employees(employee_id),
    CONSTRAINT fk_entry_roster FOREIGN KEY (roster_id) REFERENCES rosters(roster_id)
);

-- 16. Roster Validation Runs
CREATE TABLE IF NOT EXISTS roster_validation_runs (
    validation_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    roster_id INTEGER NOT NULL,
    validation_status VARCHAR(20) NOT NULL,
    total_conflicts INTEGER DEFAULT 0,
    validated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    validated_by VARCHAR(100) NULL,
    validation_scope VARCHAR(10) NOT NULL DEFAULT 'UNKNOWN'::character varying,
    validation_date DATE NULL,
    total_entries INTEGER NOT NULL DEFAULT 0,
    valid_entries INTEGER NOT NULL DEFAULT 0,
    error_count INTEGER NOT NULL DEFAULT 0,
    warning_count INTEGER NOT NULL DEFAULT 0,
    CONSTRAINT check_total_conflicts CHECK (total_conflicts >= 0),
    CONSTRAINT check_validation_counts CHECK (total_entries >= 0 AND valid_entries >= 0 AND error_count >= 0 AND warning_count >= 0 AND valid_entries <= total_entries),
    CONSTRAINT check_validation_scope CHECK (validation_scope::text = ANY (ARRAY['DAILY'::character varying, 'MONTHLY'::character varying, 'UNKNOWN'::character varying]::text[])),
    CONSTRAINT check_validation_date_scope CHECK (
        (validation_scope::text = 'DAILY'::text AND validation_date IS NOT NULL)
        OR (validation_scope::text = ANY (ARRAY['MONTHLY'::character varying, 'UNKNOWN'::character varying]::text[]) AND validation_date IS NULL)
    ),
    CONSTRAINT check_validation_status CHECK (validation_status::text = ANY (ARRAY['Passed'::character varying, 'Passed with Warnings'::character varying, 'Failed'::character varying]::text[])),
    CONSTRAINT fk_validation_roster FOREIGN KEY (roster_id) REFERENCES rosters(roster_id)
);

-- 17. Roster Conflicts (Linked to Validation Runs & Optional Roster Entry)
CREATE TABLE IF NOT EXISTS roster_conflicts (
    conflict_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    validation_id INTEGER NOT NULL,
    employee_id INTEGER NULL,
    brand_id INTEGER NULL,
    process_id INTEGER NULL,
    conflict_date DATE NOT NULL,
    conflict_type VARCHAR(50) NOT NULL,
    severity VARCHAR(20) DEFAULT 'Error'::character varying,
    description TEXT NOT NULL,
    resolution_status VARCHAR(20) DEFAULT 'Open'::character varying,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    roster_entry_id INTEGER NULL,
    CONSTRAINT check_conflict_severity CHECK (severity::text = ANY (ARRAY['Error'::character varying, 'Warning'::character varying]::text[])),
    CONSTRAINT check_resolution_status CHECK (resolution_status::text = ANY (ARRAY['Open'::character varying, 'Resolved'::character varying, 'Ignored'::character varying]::text[])),
    CONSTRAINT fk_conflict_brand FOREIGN KEY (brand_id) REFERENCES brands(brand_id),
    CONSTRAINT fk_conflict_employee FOREIGN KEY (employee_id) REFERENCES employees(employee_id),
    CONSTRAINT fk_conflict_process FOREIGN KEY (process_id) REFERENCES processes(process_id),
    CONSTRAINT fk_conflict_roster_entry FOREIGN KEY (roster_entry_id) REFERENCES roster_entries(entry_id),
    CONSTRAINT fk_conflict_validation FOREIGN KEY (validation_id) REFERENCES roster_validation_runs(validation_id)
);

-- 18. Roster Entry Audit Snapshots
CREATE TABLE IF NOT EXISTS roster_entry_audit (
    audit_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    roster_id INTEGER NOT NULL,
    entry_id INTEGER NULL,
    change_action VARCHAR(10) NOT NULL,
    old_values JSONB NULL,
    new_values JSONB NULL,
    changed_by VARCHAR(100) NULL,
    changed_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT check_audit_action CHECK (change_action::text = ANY (ARRAY['CREATE'::character varying, 'UPDATE'::character varying, 'DELETE'::character varying]::text[])),
    CONSTRAINT check_audit_values CHECK (
        (change_action::text = 'CREATE'::text AND old_values IS NULL AND new_values IS NOT NULL)
        OR (change_action::text = 'UPDATE'::text AND old_values IS NOT NULL AND new_values IS NOT NULL)
        OR (change_action::text = 'DELETE'::text AND old_values IS NOT NULL AND new_values IS NULL)
    ),
    CONSTRAINT fk_audit_roster FOREIGN KEY (roster_id) REFERENCES rosters(roster_id),
    CONSTRAINT fk_audit_roster_entry FOREIGN KEY (entry_id) REFERENCES roster_entries(entry_id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_roster_entry_audit_changed_at
    ON roster_entry_audit (changed_at);
CREATE INDEX IF NOT EXISTS idx_roster_entry_audit_entry
    ON roster_entry_audit (entry_id);
CREATE INDEX IF NOT EXISTS idx_roster_entry_audit_roster
    ON roster_entry_audit (roster_id);

-- 19. Employee Scheduling Preferences (Extension)
CREATE TABLE IF NOT EXISTS employee_preferences (
    preference_id SERIAL PRIMARY KEY,
    employee_id INTEGER NOT NULL UNIQUE
        REFERENCES employees(employee_id) ON DELETE CASCADE,
    preferred_process_id INTEGER NULL
        REFERENCES processes(process_id) ON DELETE SET NULL,
    preferred_shift_start TIME NULL,
    preferred_shift_end TIME NULL,
    preferred_off_days JSONB NOT NULL DEFAULT '[]'::jsonb,
    avoid_days JSONB NOT NULL DEFAULT '[]'::jsonb,
    max_consecutive_days INTEGER NOT NULL DEFAULT 5
        CHECK (max_consecutive_days >= 1 AND max_consecutive_days <= 7),
    notes TEXT NULL,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 20. Two-Tier Roster Approval History (Extension)
CREATE TABLE IF NOT EXISTS roster_approvals (
    approval_id SERIAL PRIMARY KEY,
    roster_id INTEGER NOT NULL
        REFERENCES rosters(roster_id) ON DELETE CASCADE,
    stage VARCHAR(40) NOT NULL
        CHECK (stage IN ('Pod Lead', 'Operations Manager')),
    decision VARCHAR(20) NOT NULL
        CHECK (decision IN ('Pending', 'Approved', 'Rejected')),
    reviewer_name VARCHAR(100) NULL,
    comments TEXT NULL,
    decided_at TIMESTAMP NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_roster_approvals_roster_id
    ON roster_approvals (roster_id, approval_id DESC);

-- 21. Operational & Published Roster Notifications (Extension)
CREATE TABLE IF NOT EXISTS roster_notifications (
    notification_id SERIAL PRIMARY KEY,
    roster_id INTEGER NULL
        REFERENCES rosters(roster_id) ON DELETE CASCADE,
    employee_id INTEGER NULL
        REFERENCES employees(employee_id) ON DELETE CASCADE,
    severity VARCHAR(20) NOT NULL DEFAULT 'info'
        CHECK (severity IN ('info', 'warning', 'critical')),
    event_type VARCHAR(60) NOT NULL,
    title VARCHAR(200) NOT NULL,
    message TEXT NOT NULL,
    is_read BOOLEAN NOT NULL DEFAULT false,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    read_at TIMESTAMP NULL
);

CREATE INDEX IF NOT EXISTS idx_roster_notifications_unread
    ON roster_notifications (is_read, created_at DESC);
