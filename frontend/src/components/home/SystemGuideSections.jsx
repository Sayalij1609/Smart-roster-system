import { useState } from 'react';
import { Link } from 'react-router-dom';
import {
  ArrowRight,
  Award,
  Bell,
  Briefcase,
  Building2,
  CalendarClock,
  CalendarDays,
  CalendarOff,
  ClipboardList,
  Database,
  FileSpreadsheet,
  GitBranch,
  HeartHandshake,
  History,
  Layers,
  LayoutDashboard,
  Lock,
  Settings2,
  ShieldCheck,
  Sparkles,
  UserCheck,
  Users,
} from 'lucide-react';

const MODULE_CATEGORIES = [
  {
    id: 'operations',
    label: 'Roster Operations',
    badgeClass: 'border-blue-200 bg-blue-50 text-blue-700',
    modules: [
      {
        title: 'Operations Dashboard',
        to: '/dashboard',
        icon: LayoutDashboard,
        desc: 'Track monthly coverage percentages, required vs assigned headcount, shortages, and process fill rates.',
      },
      {
        title: 'Roster Management & Editor',
        to: '/roster-management',
        icon: ClipboardList,
        desc: 'Create Draft versions, filter entries by date or queue, manually adjust shifts, and find eligible backups.',
      },
      {
        title: 'One-Click Auto-Generation',
        to: '/roster-management',
        icon: Sparkles,
        desc: 'Preview and commit an entire month of balanced assignments using Strict Rules, Rotating Offs, or Preferences.',
      },
      {
        title: 'Daily & Monthly Validation',
        to: '/roster-validation',
        icon: ShieldCheck,
        desc: 'Audit shifts against leaves, weekly offs, comp-offs, double bookings, and daily staffing minimums.',
      },
      {
        title: 'Audit History',
        to: '/audit-history',
        icon: History,
        desc: 'Inspect full chronological CREATE, UPDATE, and DELETE shift records with before/after change snapshots.',
      },
    ],
  },
  {
    id: 'workforce',
    label: 'Workforce & Time Off',
    badgeClass: 'border-emerald-200 bg-emerald-50 text-emerald-700',
    modules: [
      {
        title: 'Employees Directory',
        to: '/employees?tab=directory',
        icon: Users,
        desc: 'Maintain staff profiles, employee codes, team pod memberships, hire dates, and scheduling status.',
      },
      {
        title: 'Availability & Weekly Offs',
        to: '/employees?tab=availability',
        icon: CalendarClock,
        desc: 'Configure weekly working vs rest days and balance round-robin weekly offs evenly across teams.',
      },
      {
        title: 'Scheduling Preferences',
        to: '/employees?tab=preferences',
        icon: HeartHandshake,
        desc: 'Capture preferred queues, rest days, avoid days, and consecutive streak preferences per employee.',
      },
      {
        title: 'Leave Management',
        to: '/employees?tab=leaves',
        icon: CalendarOff,
        desc: 'Manage employee time-off requests; approved leaves automatically exclude staff and reconcile future shifts.',
      },
      {
        title: 'Comp-Off Management',
        to: '/employees?tab=comp-offs',
        icon: Award,
        desc: 'Track compensatory rest days so approved comp-off dates stay protected from overlapping shift assignments.',
      },
    ],
  },
  {
    id: 'masters',
    label: 'Master Data & Rules',
    badgeClass: 'border-amber-200 bg-amber-50 text-amber-800',
    modules: [
      {
        title: 'Brands',
        to: '/masters?tab=brands',
        icon: Building2,
        desc: 'Configure client accounts linked to operational queues and regional public holiday calendars.',
      },
      {
        title: 'Processes',
        to: '/masters?tab=processes',
        icon: GitBranch,
        desc: 'Add or maintain service queues such as Chat, Voice, and Claims under each client brand.',
      },
      {
        title: 'Pods',
        to: '/masters?tab=pods',
        icon: Layers,
        desc: 'Organize employees into operational team pods for team filtering and fair rest rotation.',
      },
      {
        title: 'Employee Assignments',
        to: '/masters?tab=assignments',
        icon: Briefcase,
        desc: 'Map employees to the brands and service queues they are qualified to support over effective dates.',
      },
      {
        title: 'Public Holidays',
        to: '/masters?tab=holidays',
        icon: CalendarDays,
        desc: 'Manage holiday calendars and brand holiday links surfaced automatically during scheduling checks.',
      },
      {
        title: 'Process Staffing Rules',
        to: '/masters?tab=process-rules',
        icon: Settings2,
        desc: 'Define operating weekdays (Sun–Sat), date windows, and minimum daily headcount targets.',
      },
    ],
  },
  {
    id: 'governance',
    label: 'Approvals, AI & Exports',
    badgeClass: 'border-indigo-200 bg-indigo-50 text-indigo-700',
    modules: [
      {
        title: 'Backup Finder & Plan Comparison',
        to: '/roster-management',
        icon: UserCheck,
        desc: 'Rank replacement backups out of 100 fairness points and compare scheduling strategies side-by-side.',
      },
      {
        title: 'Two-Tier Approvals & Alerts',
        to: '/roster-management',
        icon: Bell,
        desc: 'Route schedules through Pod Lead and Ops Manager sign-off and notify staff when live schedules change.',
      },
      {
        title: 'Plain-English AI Advisor',
        to: '/roster-validation',
        icon: Sparkles,
        desc: 'Summarizes schedule health and validation conflicts in everyday language with clear next-step actions.',
      },
      {
        title: 'CSV, Excel (.xlsx) & Google Sheets',
        to: '/roster-management',
        icon: FileSpreadsheet,
        desc: 'Export shift tables, multi-sheet Excel workbooks, or copy tab-formatted schedules into Google Sheets.',
      },
    ],
  },
];

const LIFECYCLE_STAGES = [
  {
    status: 'Draft',
    style: 'border-amber-200 bg-amber-50 text-amber-800',
    role: 'Planning Stage',
    detail: 'Editable workspace for auto-generation, manual shift edits, validation, and weekly-off tuning.',
  },
  {
    status: 'Pending Pod Approval',
    style: 'border-sky-200 bg-sky-50 text-sky-800',
    role: 'Tier 1 Review',
    detail: 'Submitted for Pod Lead approval or feedback back to Draft.',
  },
  {
    status: 'Pending Ops Approval',
    style: 'border-indigo-200 bg-indigo-50 text-indigo-800',
    role: 'Tier 2 Review',
    detail: 'Cleared by Pod Lead and waiting for Operations Manager approval.',
  },
  {
    status: 'Approved',
    style: 'border-teal-200 bg-teal-50 text-teal-800',
    role: 'Approved Plan',
    detail: 'Both review stages completed; ready to publish to operations teams.',
  },
  {
    status: 'Published',
    style: 'border-emerald-200 bg-emerald-50 text-emerald-700',
    role: 'Live Roster',
    detail: 'Standard editing locks; emergency adjustments create an audited amendment and team alert.',
  },
  {
    status: 'Finalised',
    style: 'border-blue-200 bg-blue-50 text-blue-700',
    role: 'Closed Period',
    detail: 'Permanent month-end lock preserving final compliance and reporting history.',
  },
];

const CORE_SYSTEM_GUARANTEES = [
  'At most one Working assignment per employee per calendar date.',
  'Approved Leaves and Comp-Offs block working shifts and prompt backup coverage on upcoming rosters.',
  'Atomic transaction saves prevent partial schedules if a validation check fails.',
  'Weekly Off Equity tracking monitors workload spread and weekend rotation fairness.',
];

function SystemGuideSections() {
  const [activeCategoryId, setActiveCategoryId] = useState('operations');
  const activeCategory =
    MODULE_CATEGORIES.find((cat) => cat.id === activeCategoryId) ||
    MODULE_CATEGORIES[0];

  return (
    <div className="space-y-6">
      {/* Workspace Capabilities Explorer */}
      <section
        id="capabilities"
        className="scroll-mt-20 space-y-5 rounded-2xl border border-slate-200/90 bg-white p-5 shadow-xs sm:p-6"
      >
        <div className="flex flex-col gap-3 lg:flex-row lg:items-end lg:justify-between">
          <div>
            <span className="inline-flex items-center gap-1.5 rounded-full border border-blue-200 bg-blue-50 px-2.5 py-0.5 text-[11px] font-bold tracking-wide text-blue-700 uppercase">
              <Database className="h-3.5 w-3.5 text-blue-600" />
              Workspace Capabilities
            </span>
            <h2 className="mt-2 font-display text-xl font-bold tracking-tight text-slate-900 sm:text-2xl">
              Explore System Capabilities
            </h2>
            <p className="mt-1 max-w-3xl text-sm text-slate-600">
              Select a functional area below to inspect features or jump straight to a workspace screen.
            </p>
          </div>

          <div className="flex flex-wrap gap-2">
            {MODULE_CATEGORIES.map((category) => {
              const selected = category.id === activeCategory.id;
              return (
                <button
                  key={category.id}
                  type="button"
                  onClick={() => setActiveCategoryId(category.id)}
                  className={`cursor-pointer rounded-xl border px-3 py-1.5 text-xs font-semibold transition ${
                    selected
                      ? 'border-blue-600 bg-gradient-to-r from-blue-600 to-indigo-600 text-white shadow-2xs'
                      : 'border-slate-200 bg-slate-50 text-slate-700 hover:border-blue-200 hover:bg-blue-50'
                  }`}
                >
                  {category.label}
                </button>
              );
            })}
          </div>
        </div>

        <div className="grid grid-cols-1 gap-3.5 md:grid-cols-2 lg:grid-cols-3">
          {activeCategory.modules.map((mod) => {
            const ModIcon = mod.icon;
            return (
              <Link
                key={mod.title}
                to={mod.to}
                className="group flex flex-col justify-between rounded-xl border border-slate-200 bg-slate-50/55 p-4 transition-all hover:border-blue-300 hover:bg-white hover:shadow-sm"
              >
                <div>
                  <div className="flex items-start justify-between gap-2.5">
                    <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-blue-200 bg-blue-50 text-blue-700 transition group-hover:bg-blue-600 group-hover:text-white">
                      <ModIcon className="h-4.5 w-4.5" />
                    </div>
                    <span
                      className={`rounded-full border px-2 py-0.5 text-[11px] font-semibold ${activeCategory.badgeClass}`}
                    >
                      {activeCategory.label}
                    </span>
                  </div>
                  <h3 className="mt-3 text-sm font-bold text-slate-900">
                    {mod.title}
                  </h3>
                  <p className="mt-1 text-xs leading-relaxed text-slate-600 sm:text-[13px]">
                    {mod.desc}
                  </p>
                </div>

                <span className="mt-3 inline-flex items-center gap-1 text-xs font-semibold text-blue-700 group-hover:text-indigo-700">
                  <span>Open Workspace</span>
                  <ArrowRight className="h-3.5 w-3.5 transition-transform group-hover:translate-x-0.5" />
                </span>
              </Link>
            );
          })}
        </div>
      </section>

      {/* Roster Lifecycle States & Safety Rules */}
      <section
        id="lifecycle"
        className="scroll-mt-20 space-y-5 rounded-2xl border border-slate-200/90 bg-white p-5 shadow-xs sm:p-6"
      >
        <div>
          <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-0.5 text-[11px] font-bold tracking-wide text-emerald-700 uppercase">
            <Lock className="h-3.5 w-3.5 text-emerald-600" />
            Roster Lifecycle &amp; Governance
          </span>
          <h2 className="mt-2 font-display text-xl font-bold tracking-tight text-slate-900 sm:text-2xl">
            From Draft Planning to Published Schedule
          </h2>
          <p className="mt-1 max-w-3xl text-sm text-slate-600">
            Clear approval and lock states ensure team schedules remain reliable from initial planning through month-end close, with older versions preserved cleanly as <strong>Archived</strong> history.
          </p>
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
          {LIFECYCLE_STAGES.map((item) => (
            <div
              key={item.status}
              className="flex flex-col justify-between rounded-xl border border-slate-200 bg-slate-50/55 p-3.5"
            >
              <div>
                <span
                  className={`inline-flex rounded-md border px-2 py-0.5 text-[11px] font-bold ${item.style}`}
                >
                  {item.status}
                </span>
                <p className="mt-2 text-[11px] font-bold uppercase tracking-wide text-slate-500">
                  {item.role}
                </p>
                <p className="mt-1 text-xs leading-relaxed text-slate-700">
                  {item.detail}
                </p>
              </div>
            </div>
          ))}
        </div>

        <div className="rounded-xl border border-slate-200 bg-gradient-to-r from-slate-50 via-blue-50/35 to-emerald-50/35 p-4">
          <h3 className="text-sm font-bold text-slate-900">
            Core Scheduling Guarantees
          </h3>
          <div className="mt-2.5 grid grid-cols-1 gap-2.5 md:grid-cols-2">
            {CORE_SYSTEM_GUARANTEES.map((guarantee) => (
              <div
                key={guarantee}
                className="flex items-start gap-2 rounded-lg border border-slate-200/80 bg-white px-3 py-2.5 text-xs leading-relaxed text-slate-700"
              >
                <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
                <span>{guarantee}</span>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* AI Advisor & Export Capabilities */}
      <section
        id="ai-exports"
        className="scroll-mt-20 grid grid-cols-1 gap-5 lg:grid-cols-2"
      >
        <div className="flex flex-col justify-between rounded-2xl border border-indigo-200/80 bg-gradient-to-br from-indigo-50/60 via-white to-blue-50/50 p-5 shadow-xs sm:p-6">
          <div className="space-y-2.5">
            <span className="inline-flex items-center gap-1.5 rounded-full border border-indigo-200 bg-white px-2.5 py-0.5 text-[11px] font-bold uppercase tracking-wide text-indigo-700">
              <Sparkles className="h-3.5 w-3.5 text-indigo-600" />
              Plain-Language AI Insights
            </span>
            <h3 className="font-display text-lg font-bold text-slate-900 sm:text-xl">
              Clear Explanations &amp; Guided Remediation
            </h3>
            <p className="text-xs leading-relaxed text-slate-700 sm:text-sm">
              Inspecting rosters and validation issues produces easy-to-follow guidance organized into plain sections:
            </p>
            <ul className="space-y-1.5 text-xs text-slate-700 sm:text-[13px]">
              <li className="flex items-start gap-2">
                <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-indigo-600" />
                <span>
                  <strong>In Simple Words:</strong> Clear explanation of schedule coverage, balance, or conflicts.
                </span>
              </li>
              <li className="flex items-start gap-2">
                <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-indigo-600" />
                <span>
                  <strong>Why It Matters:</strong> Separates blocking compliance rules from advisory staffing gaps.
                </span>
              </li>
              <li className="flex items-start gap-2">
                <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-indigo-600" />
                <span>
                  <strong>What to Do Next:</strong> Ranked backup candidates and direct links to update shifts.
                </span>
              </li>
            </ul>
          </div>

          <div className="mt-4 pt-1">
            <Link
              to="/roster-validation"
              className="inline-flex h-9 items-center gap-1.5 rounded-xl bg-gradient-to-r from-indigo-600 to-blue-600 px-4 text-xs font-semibold text-white shadow-xs transition hover:from-indigo-700 hover:to-blue-700"
            >
              <span>Open AI Validation &amp; Advisor</span>
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>
        </div>

        <div className="flex flex-col justify-between rounded-2xl border border-emerald-200/80 bg-gradient-to-br from-emerald-50/55 via-white to-sky-50/45 p-5 shadow-xs sm:p-6">
          <div className="space-y-2.5">
            <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-200 bg-white px-2.5 py-0.5 text-[11px] font-bold uppercase tracking-wide text-emerald-700">
              <FileSpreadsheet className="h-3.5 w-3.5 text-emerald-600" />
              Flexible Exports &amp; Reporting
            </span>
            <h3 className="font-display text-lg font-bold text-slate-900 sm:text-xl">
              Share Schedules via CSV, Excel, or Google Sheets
            </h3>
            <p className="text-xs leading-relaxed text-slate-700 sm:text-sm">
              Download formatted schedules anytime directly from Roster Management:
            </p>
            <div className="grid grid-cols-1 gap-2.5 pt-1 sm:grid-cols-3">
              <div className="rounded-xl border border-slate-200 bg-white p-3">
                <p className="text-xs font-bold text-slate-900">CSV Export</p>
                <p className="mt-1 text-[11px] leading-relaxed text-slate-600">
                  Clean tabular data ready for reporting tools.
                </p>
              </div>
              <div className="rounded-xl border border-emerald-200 bg-white p-3">
                <p className="text-xs font-bold text-emerald-800">Excel (.xlsx)</p>
                <p className="mt-1 text-[11px] leading-relaxed text-slate-600">
                  Multi-sheet workbook with Entries &amp; Employee Totals.
                </p>
              </div>
              <div className="rounded-xl border border-teal-200 bg-white p-3">
                <p className="text-xs font-bold text-teal-800">Google Sheets</p>
                <p className="mt-1 text-[11px] leading-relaxed text-slate-600">
                  One-click clipboard copy for instant spreadsheet paste.
                </p>
              </div>
            </div>
          </div>

          <div className="mt-4 pt-1">
            <Link
              to="/roster-management"
              className="inline-flex h-9 items-center gap-1.5 rounded-xl bg-emerald-600 px-4 text-xs font-semibold text-white shadow-xs transition hover:bg-emerald-700"
            >
              <span>Open Exports in Roster Management</span>
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>
        </div>
      </section>
    </div>
  );
}

export default SystemGuideSections;
