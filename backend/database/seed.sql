-- =============================================================================
-- Smart Roster Management System — Neon SQL Editor Bulk Seed Script
-- =============================================================================
-- Safe & Idempotent:
--   * Uses natural-key lookups (no hardcoded IDs like pod_id = 1)
--   * Safe to run even if some rows already exist
--   * Populates Pods, Brands, Processes, Rules, Employees, Assignments,
--     Weekday Availability, Holiday Calendars, Public Holidays, Brand Links,
--     Sample Leaves, Comp-Offs, and Employee Preferences.
-- =============================================================================

BEGIN;

-- -----------------------------------------------------------------------------
-- 1. Team Pods
-- -----------------------------------------------------------------------------
INSERT INTO pods (pod_name, description, status) VALUES
    ('Core Support Pod', 'Primary high-volume customer chat & claims team', 'Active'),
    ('Enterprise Operations Pod', 'Cross-trained fintech KYC & voice escalation team', 'Active'),
    ('Dedicated Specialist Pod', 'Single-resource VIP account management pod', 'Active')
ON CONFLICT DO NOTHING;

-- -----------------------------------------------------------------------------
-- 2. Client Brands
-- -----------------------------------------------------------------------------
INSERT INTO brands (brand_code, brand_name, description, status) VALUES
    ('ACME', 'Acme Commerce', 'E-commerce support & claims brand (multi-resource)', 'Active'),
    ('NOVA', 'Nova FinTech', 'Financial onboarding & customer desk (multi-resource)', 'Active'),
    ('APEX', 'Apex Luxury', 'Dedicated VIP concierge brand (single-resource example)', 'Active')
ON CONFLICT DO NOTHING;

-- -----------------------------------------------------------------------------
-- 3. Processes (Service Queues per Brand)
-- -----------------------------------------------------------------------------
INSERT INTO processes (brand_id, process_code, process_name, description, status)
SELECT b.brand_id, v.process_code, v.process_name, v.description, 'Active'
FROM (VALUES
    ('ACME', 'ACME_CHAT',   'Acme Live Chat',      '7-day live customer chat queue'),
    ('ACME', 'ACME_CLAIMS', 'Acme Claims Desk',    'Weekday order claims & refunds desk'),
    ('NOVA', 'NOVA_KYC',    'Nova KYC Review',     'Mon-Sat identity verification queue'),
    ('NOVA', 'NOVA_VOICE',  'Nova Support Desk',   'Weekday inbound account escalation desk'),
    ('APEX', 'APEX_VIP',    'Apex VIP Concierge',  'Single-specialist luxury concierge queue')
) AS v(brand_code, process_code, process_name, description)
JOIN brands b ON b.brand_code = v.brand_code
ON CONFLICT DO NOTHING;

-- -----------------------------------------------------------------------------
-- 4. Process Staffing Rules & 7-Day Staffing Requirements (0=Sun .. 6=Sat)
-- -----------------------------------------------------------------------------
INSERT INTO process_rules (process_id, operating_type, effective_from, effective_to)
SELECT
    p.process_id,
    'Weekly',
    (date_trunc('year', CURRENT_DATE) - INTERVAL '1 year')::date,
    NULL
FROM processes p
WHERE p.process_code IN ('ACME_CHAT', 'ACME_CLAIMS', 'NOVA_KYC', 'NOVA_VOICE', 'APEX_VIP')
  AND NOT EXISTS (
      SELECT 1 FROM process_rules pr WHERE pr.process_id = p.process_id
  );

INSERT INTO process_day_rules (rule_id, day_of_week, is_operational, minimum_staff)
SELECT
    pr.rule_id,
    d.day_of_week,
    d.is_operational,
    d.minimum_staff
FROM process_rules pr
JOIN processes p ON p.process_id = pr.process_id
JOIN (VALUES
    -- ACME_CHAT: 7 days a week (Mon-Fri: 2 staff, Sat/Sun: 1 staff)
    ('ACME_CHAT', 0, true, 1), ('ACME_CHAT', 1, true, 2), ('ACME_CHAT', 2, true, 2),
    ('ACME_CHAT', 3, true, 2), ('ACME_CHAT', 4, true, 2), ('ACME_CHAT', 5, true, 2), ('ACME_CHAT', 6, true, 1),
    -- ACME_CLAIMS: Mon-Fri (1 staff), Sat/Sun closed
    ('ACME_CLAIMS', 0, false, 0), ('ACME_CLAIMS', 1, true, 1), ('ACME_CLAIMS', 2, true, 1),
    ('ACME_CLAIMS', 3, true, 1), ('ACME_CLAIMS', 4, true, 1), ('ACME_CLAIMS', 5, true, 1), ('ACME_CLAIMS', 6, false, 0),
    -- NOVA_KYC: Mon-Fri (2 staff), Sat (1 staff), Sun closed
    ('NOVA_KYC', 0, false, 0), ('NOVA_KYC', 1, true, 2), ('NOVA_KYC', 2, true, 2),
    ('NOVA_KYC', 3, true, 2), ('NOVA_KYC', 4, true, 2), ('NOVA_KYC', 5, true, 2), ('NOVA_KYC', 6, true, 1),
    -- NOVA_VOICE: Mon-Fri (1 staff), Sat/Sun closed
    ('NOVA_VOICE', 0, false, 0), ('NOVA_VOICE', 1, true, 1), ('NOVA_VOICE', 2, true, 1),
    ('NOVA_VOICE', 3, true, 1), ('NOVA_VOICE', 4, true, 1), ('NOVA_VOICE', 5, true, 1), ('NOVA_VOICE', 6, false, 0),
    -- APEX_VIP: Mon-Fri (1 staff), Sat/Sun closed
    ('APEX_VIP', 0, false, 0), ('APEX_VIP', 1, true, 1), ('APEX_VIP', 2, true, 1),
    ('APEX_VIP', 3, true, 1), ('APEX_VIP', 4, true, 1), ('APEX_VIP', 5, true, 1), ('APEX_VIP', 6, false, 0)
) AS d(process_code, day_of_week, is_operational, minimum_staff)
  ON d.process_code = p.process_code
ON CONFLICT DO NOTHING;

-- -----------------------------------------------------------------------------
-- 5. Employees (10 Staff across 3 Pods)
-- -----------------------------------------------------------------------------
INSERT INTO employees (employee_code, full_name, email, phone, joining_date, pod_id, status)
SELECT
    v.employee_code,
    v.full_name,
    v.email,
    v.phone,
    (date_trunc('year', CURRENT_DATE) - INTERVAL '1 year')::date,
    pods.pod_id,
    'Active'
FROM (VALUES
    ('EMP101', 'Aarav Sharma',  'aarav.sharma@smartroster.dev',  '9876543101', 'Core Support Pod'),
    ('EMP102', 'Riya Verma',    'riya.verma@smartroster.dev',    '9876543102', 'Core Support Pod'),
    ('EMP103', 'Kabir Mehta',   'kabir.mehta@smartroster.dev',   '9876543103', 'Core Support Pod'),
    ('EMP104', 'Sneha Iyer',    'sneha.iyer@smartroster.dev',    '9876543104', 'Core Support Pod'),
    ('EMP105', 'Vikram Rao',    'vikram.rao@smartroster.dev',    '9876543105', 'Enterprise Operations Pod'),
    ('EMP106', 'Ananya Roy',    'ananya.roy@smartroster.dev',    '9876543106', 'Enterprise Operations Pod'),
    ('EMP107', 'Rohan Das',     'rohan.das@smartroster.dev',     '9876543107', 'Enterprise Operations Pod'),
    ('EMP108', 'Meera Nair',    'meera.nair@smartroster.dev',    '9876543108', 'Enterprise Operations Pod'),
    ('EMP109', 'Dev Kapoor',    'dev.kapoor@smartroster.dev',    '9876543109', 'Enterprise Operations Pod'),
    ('EMP110', 'Tanya Singh',   'tanya.singh@smartroster.dev',   '9876543110', 'Dedicated Specialist Pod')
) AS v(employee_code, full_name, email, phone, pod_name)
JOIN pods ON pods.pod_name = v.pod_name
ON CONFLICT DO NOTHING;

-- -----------------------------------------------------------------------------
-- 6. Employee Brand + Process Assignments (Cross-Trained & Dedicated Staff)
-- -----------------------------------------------------------------------------
INSERT INTO employee_assignments (employee_id, brand_id, process_id, start_date, end_date, status)
SELECT
    e.employee_id,
    b.brand_id,
    p.process_id,
    (date_trunc('year', CURRENT_DATE) - INTERVAL '1 year')::date,
    NULL,
    'Active'
FROM (VALUES
    ('EMP101', 'ACME', 'ACME_CHAT'),
    ('EMP101', 'ACME', 'ACME_CLAIMS'),
    ('EMP102', 'ACME', 'ACME_CHAT'),
    ('EMP102', 'ACME', 'ACME_CLAIMS'),
    ('EMP103', 'ACME', 'ACME_CHAT'),
    ('EMP104', 'ACME', 'ACME_CHAT'),
    ('EMP105', 'ACME', 'ACME_CLAIMS'),
    ('EMP105', 'NOVA', 'NOVA_KYC'),
    ('EMP106', 'NOVA', 'NOVA_KYC'),
    ('EMP107', 'NOVA', 'NOVA_KYC'),
    ('EMP107', 'NOVA', 'NOVA_VOICE'),
    ('EMP108', 'NOVA', 'NOVA_KYC'),
    ('EMP109', 'NOVA', 'NOVA_VOICE'),
    ('EMP110', 'APEX', 'APEX_VIP')
) AS v(employee_code, brand_code, process_code)
JOIN employees e ON e.employee_code = v.employee_code
JOIN brands b ON b.brand_code = v.brand_code
JOIN processes p ON p.brand_id = b.brand_id AND p.process_code = v.process_code
WHERE NOT EXISTS (
    SELECT 1
    FROM employee_assignments ea
    WHERE ea.employee_id = e.employee_id
      AND ea.brand_id = b.brand_id
      AND ea.process_id = p.process_id
);

-- -----------------------------------------------------------------------------
-- 7. Employee Weekday Availability & Staggered Weekly Offs (0=Sun .. 6=Sat)
-- -----------------------------------------------------------------------------
-- Standard Mon-Fri schedule (Sun/Sat off) for most staff; staggered weekly offs
-- for EMP103 (Tue/Wed off), EMP104 (Thu/Fri off), and EMP108 (Sun/Mon off)
-- so weekend-active queues (ACME_CHAT, NOVA_KYC) remain covered.
INSERT INTO employee_availability (employee_id, day_of_week, availability_type, effective_from, effective_to)
SELECT
    e.employee_id,
    dow.day_num,
    CASE
        WHEN e.employee_code = 'EMP103' AND dow.day_num IN (2, 3) THEN 'Weekly Off'
        WHEN e.employee_code = 'EMP104' AND dow.day_num IN (4, 5) THEN 'Weekly Off'
        WHEN e.employee_code = 'EMP108' AND dow.day_num IN (0, 1) THEN 'Weekly Off'
        WHEN e.employee_code NOT IN ('EMP103', 'EMP104', 'EMP108') AND dow.day_num IN (0, 6) THEN 'Weekly Off'
        ELSE 'Available'
    END,
    (date_trunc('year', CURRENT_DATE) - INTERVAL '1 year')::date,
    NULL
FROM employees e
CROSS JOIN (VALUES (0), (1), (2), (3), (4), (5), (6)) AS dow(day_num)
WHERE e.employee_code IN (
    'EMP101', 'EMP102', 'EMP103', 'EMP104', 'EMP105',
    'EMP106', 'EMP107', 'EMP108', 'EMP109', 'EMP110'
)
AND NOT EXISTS (
    SELECT 1
    FROM employee_availability av
    WHERE av.employee_id = e.employee_id
      AND av.day_of_week = dow.day_num
);

-- -----------------------------------------------------------------------------
-- 8. Holiday Calendars, Public Holidays & Brand Links
-- -----------------------------------------------------------------------------
INSERT INTO holiday_calendars (calendar_name, description, status) VALUES
    ('India National Holidays', 'Standard India public holiday schedule for Acme & Apex', 'Active'),
    ('Global Client Holidays',  'Global holiday calendar assigned to Nova FinTech', 'Active')
ON CONFLICT DO NOTHING;

INSERT INTO public_holidays (calendar_id, holiday_name, holiday_date, description)
SELECT hc.calendar_id, v.holiday_name, v.holiday_date, v.description
FROM (VALUES
    ('India National Holidays', 'Republic Day',         make_date(EXTRACT(YEAR FROM CURRENT_DATE)::int, 1, 26), 'National holiday'),
    ('India National Holidays', 'Independence Day',     make_date(EXTRACT(YEAR FROM CURRENT_DATE)::int, 8, 15), 'National holiday'),
    ('India National Holidays', 'Gandhi Jayanti',       make_date(EXTRACT(YEAR FROM CURRENT_DATE)::int, 10, 2), 'National holiday'),
    ('India National Holidays', 'Regional Client Holiday', (date_trunc('week', date_trunc('month', CURRENT_DATE) + INTERVAL '14 days') + INTERVAL '4 days')::date, 'Current-month sample holiday (Friday)'),
    ('Global Client Holidays',  'New Year Holiday',     make_date(EXTRACT(YEAR FROM CURRENT_DATE)::int, 1, 1),  'Global bank holiday'),
    ('Global Client Holidays',  'Christmas Day',        make_date(EXTRACT(YEAR FROM CURRENT_DATE)::int, 12, 25), 'Global bank holiday')
) AS v(calendar_name, holiday_name, holiday_date, description)
JOIN holiday_calendars hc ON hc.calendar_name = v.calendar_name
ON CONFLICT DO NOTHING;

INSERT INTO holiday_calendar_brands (calendar_id, brand_id, effective_from, effective_to)
SELECT
    hc.calendar_id,
    b.brand_id,
    (date_trunc('year', CURRENT_DATE) - INTERVAL '1 year')::date,
    NULL
FROM (VALUES
    ('India National Holidays', 'ACME'),
    ('India National Holidays', 'APEX'),
    ('Global Client Holidays',  'NOVA')
) AS v(calendar_name, brand_code)
JOIN holiday_calendars hc ON hc.calendar_name = v.calendar_name
JOIN brands b ON b.brand_code = v.brand_code
WHERE NOT EXISTS (
    SELECT 1
    FROM holiday_calendar_brands hcb
    WHERE hcb.calendar_id = hc.calendar_id
      AND hcb.brand_id = b.brand_id
);

-- -----------------------------------------------------------------------------
-- 9. Sample Leaves & Compensatory Offs (Anchored to Current Month Weekdays)
-- -----------------------------------------------------------------------------
INSERT INTO leaves (employee_id, start_date, end_date, leave_type, reason, status, approved_by)
SELECT
    e.employee_id,
    v.start_date,
    v.end_date,
    v.leave_type,
    v.reason,
    v.status,
    v.approved_by
FROM (VALUES
    (
        'EMP102',
        (date_trunc('week', date_trunc('month', CURRENT_DATE) + INTERVAL '7 days') + INTERVAL '1 day')::date,
        (date_trunc('week', date_trunc('month', CURRENT_DATE) + INTERVAL '7 days') + INTERVAL '2 days')::date,
        'Casual',
        'Planned family event',
        'Approved',
        'ops_manager'
    ),
    (
        'EMP107',
        (date_trunc('week', date_trunc('month', CURRENT_DATE) + INTERVAL '14 days') + INTERVAL '3 days')::date,
        (date_trunc('week', date_trunc('month', CURRENT_DATE) + INTERVAL '14 days') + INTERVAL '3 days')::date,
        'Sick',
        'Medical appointment',
        'Pending',
        NULL
    ),
    (
        'EMP110',
        (date_trunc('week', date_trunc('month', CURRENT_DATE) + INTERVAL '14 days') + INTERVAL '2 days')::date,
        (date_trunc('week', date_trunc('month', CURRENT_DATE) + INTERVAL '14 days') + INTERVAL '2 days')::date,
        'Casual',
        'Single-resource specialist planned leave (tests shortfall alert)',
        'Approved',
        'ops_manager'
    )
) AS v(employee_code, start_date, end_date, leave_type, reason, status, approved_by)
JOIN employees e ON e.employee_code = v.employee_code
WHERE NOT EXISTS (
    SELECT 1
    FROM leaves l
    WHERE l.employee_id = e.employee_id
      AND l.start_date = v.start_date
);

INSERT INTO comp_offs (employee_id, earned_date, off_date, status, approved_by)
SELECT
    e.employee_id,
    (date_trunc('week', date_trunc('month', CURRENT_DATE)) - INTERVAL '1 day')::date,
    (date_trunc('week', date_trunc('month', CURRENT_DATE) + INTERVAL '7 days') + INTERVAL '3 days')::date,
    'Approved',
    'ops_manager'
FROM employees e
WHERE e.employee_code = 'EMP103'
  AND NOT EXISTS (
      SELECT 1
      FROM comp_offs c
      WHERE c.employee_id = e.employee_id
        AND c.earned_date = (date_trunc('week', date_trunc('month', CURRENT_DATE)) - INTERVAL '1 day')::date
  );

-- -----------------------------------------------------------------------------
-- 10. Employee Scheduling Preferences (Optional Fairness & Preference Signals)
-- -----------------------------------------------------------------------------
INSERT INTO employee_preferences (
    employee_id,
    preferred_process_id,
    preferred_shift_start,
    preferred_shift_end,
    preferred_off_days,
    avoid_days,
    max_consecutive_days,
    notes
)
SELECT
    e.employee_id,
    p.process_id,
    TIME '09:00:00',
    TIME '18:00:00',
    v.preferred_off_days::jsonb,
    v.avoid_days::jsonb,
    v.max_consecutive_days,
    v.notes
FROM (VALUES
    ('EMP101', 'ACME_CHAT',   '[0, 6]', '[]',  5, 'Prefers morning chat coverage'),
    ('EMP103', 'ACME_CHAT',   '[2, 3]', '[4]', 5, 'Weekend support specialist (Tue/Wed off)'),
    ('EMP106', 'NOVA_KYC',    '[0, 6]', '[]',  5, 'Primary KYC reviewer'),
    ('EMP110', 'APEX_VIP',    '[0, 6]', '[]',  5, 'Dedicated Apex VIP single specialist')
) AS v(employee_code, process_code, preferred_off_days, avoid_days, max_consecutive_days, notes)
JOIN employees e ON e.employee_code = v.employee_code
JOIN processes p ON p.process_code = v.process_code
ON CONFLICT DO NOTHING;

COMMIT;
