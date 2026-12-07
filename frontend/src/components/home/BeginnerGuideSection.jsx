import { Link } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Compass,
  Eye,
  HelpCircle,
  MousePointerClick,
  Sparkles,
} from 'lucide-react';

const FIRST_TIME_DATA_STEPS = [
  {
    step: '01',
    dataName: 'Brand',
    where: 'Master & Setup -> Brands',
    whatToAdd: 'Create your client or business name and code (status: Active).',
    whyItMatters: 'Every queue and holiday calendar belongs to a Brand.',
    to: '/masters?tab=brands',
  },
  {
    step: '02',
    dataName: 'Process (Queue)',
    where: 'Master & Setup -> Processes',
    whatToAdd: 'Add a service queue under that Brand (for example: Chat Support or Claims).',
    whyItMatters: 'Rosters calculate staffing requirements for each active Process.',
    to: '/masters?tab=processes',
  },
  {
    step: '03',
    dataName: 'Team Pod',
    where: 'Master & Setup -> Pods',
    whatToAdd: 'Create one or more team groups (Pods) to organize employees.',
    whyItMatters: 'Helps balance team rest rotations cleanly.',
    to: '/masters?tab=pods',
  },
  {
    step: '04',
    dataName: 'Staffing Rule',
    where: 'Master & Setup -> Staffing Rules',
    whatToAdd:
      'Pick the Process, set Effective From date, turn ON working weekdays (Sun–Sat), and enter Minimum Staff needed daily.',
    whyItMatters: 'Tells the generator how many workers to schedule each day.',
    to: '/masters?tab=process-rules',
  },
  {
    step: '05',
    dataName: 'Employees',
    where: 'Employees & Time Off -> Employees Directory',
    whatToAdd: 'Add your team members (Employee Code, Full Name, Pod, status Active).',
    whyItMatters: 'Only Active employees can be assigned shifts.',
    to: '/employees?tab=directory',
  },
  {
    step: '06',
    dataName: 'Employee Assignment',
    where: 'Master & Setup -> Employee Assignments',
    whatToAdd:
      'Link each employee to the Brand + Process they are trained on, with an Active Effective From date.',
    whyItMatters: 'Proves which employees are qualified to work in each queue.',
    to: '/masters?tab=assignments',
  },
  {
    step: '07',
    dataName: 'Weekly Availability',
    where: 'Employees & Time Off -> Availability & Weekly Offs',
    whatToAdd:
      'Mark working weekdays as Available and rest days as Weekly Off (or click Balance Team Weekly Offs).',
    whyItMatters:
      'Important: employees need Available rules on working weekdays to be picked automatically.',
    to: '/employees?tab=availability',
  },
];

const CLICK_SEQUENCE = [
  'Open Roster Planning -> Roster Management',
  'Click "Create Draft Roster" -> Pick Month & Year',
  'Click "Auto-Generate Roster" on the empty Draft',
  'Pick Weekly-Off Strategy & optional Shift Times',
  'Inspect Preview -> Click "Generate & Save"',
];

function BeginnerGuideSection() {
  return (
    <section
      id="first-time-guide"
      className="scroll-mt-20 space-y-6 rounded-2xl border border-blue-200/80 bg-gradient-to-b from-white via-sky-50/25 to-white p-5 shadow-xs sm:p-6"
    >
      {/* Header */}
      <div className="flex flex-col gap-3 lg:flex-row lg:items-end lg:justify-between">
        <div>
          <span className="inline-flex items-center gap-1.5 rounded-full border border-sky-200 bg-sky-50 px-2.5 py-0.5 text-[11px] font-bold tracking-wide text-sky-800 uppercase">
            <Compass className="h-3.5 w-3.5 text-sky-600" />
            Beginner&apos;s Quick-Start Walkthrough
          </span>
          <h2 className="mt-2 font-display text-xl font-bold tracking-tight text-slate-900 sm:text-2xl">
            First Time Opening the System? Start Here
          </h2>
          <p className="mt-1 max-w-3xl text-sm text-slate-600">
            Follow this exact checklist showing which screen to open, what data to add, what buttons to click to generate a roster, and how to read the results with AI Insights.
          </p>
        </div>

        <Link
          to="/roster-management"
          className="inline-flex h-9 shrink-0 items-center gap-1.5 self-start rounded-xl bg-gradient-to-r from-blue-600 to-indigo-600 px-4 text-xs font-semibold text-white shadow-xs transition hover:from-blue-700 hover:to-indigo-700 lg:self-auto"
        >
          <MousePointerClick className="h-3.5 w-3.5" />
          <span>Go to Roster Management</span>
          <ArrowRight className="h-3.5 w-3.5" />
        </Link>
      </div>

      {/* Block 1: Where to Add Which Data */}
      <div className="overflow-hidden rounded-xl border border-slate-200 bg-white">
        <div className="border-b border-slate-200 bg-slate-50/90 px-4 py-3 sm:px-5">
          <h3 className="text-sm font-bold text-slate-900">
            1. Where to Add Setup Data Before Generating a Roster (One-Time Order)
          </h3>
          <p className="mt-0.5 text-xs text-slate-600">
            Optional extras like <strong>Leaves</strong>, <strong>Comp-Offs</strong>, <strong>Public Holidays</strong>, and <strong>Preferences</strong> can also be added under Workforce and Master &amp; Setup anytime.
          </p>
        </div>

        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-left text-xs sm:text-[13px]">
            <thead className="bg-slate-50/60 text-[11px] font-bold tracking-wide text-slate-500 uppercase">
              <tr>
                <th className="px-4 py-2.5">Step</th>
                <th className="px-4 py-2.5">Data to Add</th>
                <th className="px-4 py-2.5">Where to Open in Sidebar</th>
                <th className="px-4 py-2.5">What to Enter</th>
                <th className="px-4 py-2.5">Why It Is Needed</th>
                <th className="px-4 py-2.5 text-right">Go</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 bg-white">
              {FIRST_TIME_DATA_STEPS.map((row) => (
                <tr key={row.step} className="hover:bg-blue-50/35">
                  <td className="px-4 py-3 font-mono text-xs font-bold text-blue-700">
                    {row.step}
                  </td>
                  <td className="whitespace-nowrap px-4 py-3 font-bold text-slate-900">
                    {row.dataName}
                  </td>
                  <td className="px-4 py-3 font-medium text-indigo-700">
                    {row.where}
                  </td>
                  <td className="px-4 py-3 text-slate-700">{row.whatToAdd}</td>
                  <td className="px-4 py-3 text-slate-600">{row.whyItMatters}</td>
                  <td className="whitespace-nowrap px-4 py-3 text-right">
                    <Link
                      to={row.to}
                      className="inline-flex items-center gap-1 rounded-lg border border-blue-200 bg-blue-50 px-2.5 py-1 text-xs font-semibold text-blue-700 transition hover:bg-blue-100"
                    >
                      <span>Open</span>
                      <ArrowRight className="h-3 w-3" />
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Block 2: Exact Click Path to Generate Roster */}
      <div className="rounded-xl border border-slate-200 bg-slate-50/80 p-4 sm:p-5">
        <div className="flex items-center gap-2">
          <MousePointerClick className="h-4 w-4 text-blue-600" />
          <h3 className="text-sm font-bold text-slate-900">
            2. Exactly What to Click to Generate Your Roster
          </h3>
        </div>
        <div className="mt-3 grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-5">
          {CLICK_SEQUENCE.map((label, idx) => (
            <div
              key={label}
              className="flex items-start gap-2.5 rounded-xl border border-slate-200 bg-white p-3 shadow-2xs"
            >
              <span className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-blue-600 text-[11px] font-bold text-white">
                {idx + 1}
              </span>
              <span className="text-xs leading-relaxed font-medium text-slate-800">
                {label}
              </span>
            </div>
          ))}
        </div>
      </div>

      {/* Block 3: How to Understand the Generated Roster + Using AI Analysis */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {/* How to Read Your Generated Roster */}
        <div className="rounded-xl border border-emerald-200/80 bg-emerald-50/35 p-4 sm:p-5">
          <div className="flex items-center gap-2">
            <Eye className="h-4.5 w-4.5 text-emerald-700" />
            <h3 className="text-sm font-bold text-slate-900 sm:text-base">
              3. How to Understand the Generated Roster
            </h3>
          </div>

          <ul className="mt-3 space-y-2.5 text-xs leading-relaxed text-slate-700 sm:text-[13px]">
            <li className="flex items-start gap-2">
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
              <span>
                <strong>Draft vs Published Status:</strong> Your newly generated schedule starts as a <strong>Draft</strong> so you can freely adjust any shift before submitting for approval or clicking <strong>Publish Roster</strong>.
              </span>
            </li>
            <li className="flex items-start gap-2">
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
              <span>
                <strong>Required vs Assigned &amp; Shortage:</strong> Open <strong>Operations Dashboard</strong> to see whether every day is covered. <strong>Shortage = 0</strong> means full staffing; any positive shortage shows how many extra shifts still need a backup.
              </span>
            </li>
            <li className="flex items-start gap-2">
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
              <span>
                <strong>Shift Labels:</strong> <strong>Working</strong> = scheduled on shift; <strong>Weekly Off</strong>, <strong>Leave</strong>, <strong>Comp-Off</strong>, and <strong>Public Holiday Off</strong> show non-working days clearly.
              </span>
            </li>
            <li className="flex items-start gap-2">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
              <span>
                <strong>Errors vs Warnings in Validation:</strong> Red <strong>Errors</strong> mean a scheduling rule was broken (such as working during Approved Leave) and should be fixed. Amber <strong>Warnings</strong> highlight days short of minimum staff targets.
              </span>
            </li>
          </ul>
        </div>

        {/* How to Use AI Analysis */}
        <div className="rounded-xl border border-indigo-200/80 bg-indigo-50/40 p-4 sm:p-5">
          <div className="flex items-center gap-2">
            <Sparkles className="h-4.5 w-4.5 text-indigo-600" />
            <h3 className="text-sm font-bold text-slate-900 sm:text-base">
              4. Using Friendly AI Analysis to Check &amp; Fix Your Roster
            </h3>
          </div>

          <ul className="mt-3 space-y-2.5 text-xs leading-relaxed text-slate-700 sm:text-[13px]">
            <li className="flex items-start gap-2">
              <HelpCircle className="mt-0.5 h-4 w-4 shrink-0 text-indigo-600" />
              <span>
                <strong>Full Roster Summary:</strong> Click <strong>AI Explain Roster</strong> on the Dashboard or <strong>AI Analysis</strong> in Roster Management to get a simple-English overview of <em>What Looks Good</em>, <em>What Needs Attention</em>, and <em>Step-by-Step Next Actions</em>.
              </span>
            </li>
            <li className="flex items-start gap-2">
              <HelpCircle className="mt-0.5 h-4 w-4 shrink-0 text-indigo-600" />
              <span>
                <strong>Conflict Diagnosis:</strong> In <strong>Roster Validation</strong>, click <strong>AI Diagnose Run</strong> for an overall plain-language summary, or click <strong>Explain</strong> on any single conflict row.
              </span>
            </li>
            <li className="flex items-start gap-2">
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-indigo-600" />
              <span>
                <strong>Automatic Replacement Picks:</strong> Each AI explanation lists top available backup staff scored by fairness—just click <strong>Open Roster Management to Apply Backup</strong> or use <strong>Find Backups</strong> to fill the open slot cleanly.
              </span>
            </li>
            <li className="flex items-start gap-2">
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-indigo-600" />
              <span>
                <strong>Check Team Balance:</strong> Click <strong>Equity Report</strong> inside Roster Management to confirm working days and weekend shifts are distributed fairly across your team.
              </span>
            </li>
          </ul>
        </div>
      </div>
    </section>
  );
}

export default BeginnerGuideSection;
