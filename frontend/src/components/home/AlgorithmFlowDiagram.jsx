import { useState } from 'react';
import {
  ArrowRight,
  CalendarSearch,
  CheckCircle2,
  Cpu,
  Filter,
  GitMerge,
  Lightbulb,
  Lock,
  RefreshCw,
  Scale,
  ShieldCheck,
  XCircle,
} from 'lucide-react';

const ALGORITHM_STAGES = [
  {
    id: 'stage-1',
    step: 'Stage 1',
    title: 'Draft & Safety Lock',
    shortDesc: 'Protects saved edits before generation starts.',
    icon: Lock,
    accent: 'from-blue-600 to-indigo-600',
    badgeClass: 'border-blue-200 bg-blue-50 text-blue-700',
    summary:
      'Before scheduling anyone, the engine confirms your selected schedule is a Draft with zero existing shift entries so live schedules or manual adjustments are never overwritten.',
    inputs: ['Target Month & Year', 'Draft Roster', 'Empty Roster Check'],
    outputs: ['Verified Empty Draft Ready to Schedule'],
    rules: [
      'Published, Approved, Finalised, and Archived schedules remain protected.',
      'Drafts with manual entries pause generation automatically to preserve your edits.',
    ],
  },
  {
    id: 'stage-2',
    step: 'Stage 2',
    title: 'Daily Demand Scan',
    shortDesc: 'Reads Day 1 to Day 31 staffing targets.',
    icon: CalendarSearch,
    accent: 'from-sky-500 to-blue-600',
    badgeClass: 'border-sky-200 bg-sky-50 text-sky-800',
    summary:
      'Scans each day of the calendar month in order, identifies active processes with effective staffing rules for that date, and reads operational weekdays and minimum required headcount.',
    inputs: ['Active Processes', 'Staffing Rules', 'Weekday Calendar'],
    outputs: ['Daily Open Queues', 'Required Headcount per Queue'],
    rules: [
      'Non-operational weekdays require zero shifts automatically.',
      'Date-effective rules apply mid-month staffing changes on exact target dates.',
    ],
  },
  {
    id: 'stage-3',
    step: 'Stage 3',
    title: '7 Eligibility Gates',
    shortDesc: 'Filters out unavailable or on-leave staff.',
    icon: Filter,
    accent: 'from-emerald-600 to-teal-600',
    badgeClass: 'border-emerald-200 bg-emerald-50 text-emerald-700',
    summary:
      'Every employee must clear all 7 strict eligibility checks for a process on a given day before entering the candidate pool.',
    inputs: ['Employee Profile', 'Queue Assignments', 'Weekly Availability', 'Leaves & Comp-Offs'],
    outputs: ['Verified Candidate Pool per Queue'],
    rules: [
      'Active status, active Brand/Process assignment, and open operating day.',
      'Marked Available on that weekday (not Weekly Off), with no Approved Leave or Comp-Off.',
      'Not already assigned another Working shift on that same calendar date.',
      'Fair Rotating Offs mode softly rests teammates reaching weekly limits without causing shortages.',
    ],
  },
  {
    id: 'stage-4',
    step: 'Stage 4',
    title: 'Fairness & Preferences',
    shortDesc: 'Prioritizes well-rested teammates evenly.',
    icon: Scale,
    accent: 'from-indigo-600 to-blue-700',
    badgeClass: 'border-indigo-200 bg-indigo-50 text-indigo-700',
    summary:
      'Sorts eligible staff from lightest monthly workload to heaviest so shifts rotate fairly across the month, optionally favoring team preferences where staffing allows.',
    inputs: ['Monthly Shift Count', 'Consecutive Days Worked', 'Staff Preferences'],
    outputs: ['Ordered Priority List per Queue'],
    rules: [
      '1st Priority: Fewest working days completed so far this month.',
      '2nd Priority: Fewest consecutive working days leading into the date.',
      '3rd Priority: Longest rest interval since the employee last worked.',
      'Preferences gently adjust ordering for preferred queues/rest days without reducing coverage.',
    ],
  },
  {
    id: 'stage-5',
    step: 'Stage 5',
    title: 'Global Matching',
    shortDesc: 'Swaps cross-trained staff to prevent gaps.',
    icon: GitMerge,
    accent: 'from-cyan-600 to-blue-600',
    badgeClass: 'border-cyan-200 bg-cyan-50 text-cyan-800',
    summary:
      'Tightest queues with fewest backup options are slotted first, using global bipartite matching to re-route flexible multi-skill teammates whenever two queues compete for the same person.',
    inputs: ['Queue Flexibility Buffer', 'Ranked Candidate Pools'],
    outputs: ['Maximum-Coverage Fair Daily Plan'],
    rules: [
      'Tightly staffed queues are prioritized before flexible queues.',
      'Augmenting-path matching swaps cross-trained staff automatically rather than greedy picking.',
      'Maximizes overall shift fill rate across the whole day.',
    ],
  },
  {
    id: 'stage-6',
    step: 'Stage 6',
    title: 'Save & Auto-Healing',
    shortDesc: 'Commits safely and handles future leaves.',
    icon: RefreshCw,
    accent: 'from-teal-600 to-emerald-600',
    badgeClass: 'border-teal-200 bg-teal-50 text-teal-800',
    summary:
      'Commits the entire month inside a single protected transaction with complete audit records. Later leave or weekly-off changes automatically trigger backup checks on upcoming shifts.',
    inputs: ['Approved Plan', 'Default Shift Times', 'Future Leave Updates'],
    outputs: ['Saved Schedule Entries', 'Audit Snapshots', 'Team Notifications'],
    rules: [
      'Single-transaction commit prevents partial or inconsistent schedule saves.',
      'Every generated shift creates an audit trail snapshot.',
      'Upcoming schedule disruptions recommend or assign the top-ranked backup automatically.',
    ],
  },
];

function AlgorithmFlowDiagram() {
  const [selectedStageId, setSelectedStageId] = useState('stage-5');
  const activeStage =
    ALGORITHM_STAGES.find((stage) => stage.id === selectedStageId) ||
    ALGORITHM_STAGES[0];
  const ActiveIcon = activeStage.icon;

  return (
    <section
      id="algorithm-flow"
      className="scroll-mt-20 space-y-5 rounded-2xl border border-slate-200/90 bg-white p-5 shadow-xs sm:p-6"
    >
      <div>
        <span className="inline-flex items-center gap-1.5 rounded-full border border-indigo-200 bg-indigo-50 px-2.5 py-0.5 text-[11px] font-bold tracking-wide text-indigo-700 uppercase">
          <Cpu className="h-3.5 w-3.5 text-indigo-600" />
          Scheduling Algorithm Flow
        </span>
        <h2 className="mt-2 font-display text-xl font-bold tracking-tight text-slate-900 sm:text-2xl">
          How Smart Roster Calculates Balanced, Conflict-Free Schedules
        </h2>
        <p className="mt-1 max-w-3xl text-sm text-slate-600">
          Select any stage below to inspect how team availability, workload fairness, and staffing minimums combine into a complete monthly schedule.
        </p>
      </div>

      {/* Connected 6-Stage Pipeline */}
      <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
        {ALGORITHM_STAGES.map((stage, idx) => {
          const StageIcon = stage.icon;
          const isSelected = stage.id === activeStage.id;

          return (
            <div key={stage.id} className="flex items-stretch gap-1.5">
              <button
                type="button"
                onClick={() => setSelectedStageId(stage.id)}
                className={`group flex w-full cursor-pointer flex-col justify-between rounded-xl border p-3.5 text-left transition-all ${
                  isSelected
                    ? 'border-blue-500 bg-gradient-to-b from-blue-50/90 to-indigo-50/50 shadow-sm ring-2 ring-blue-500/15'
                    : 'border-slate-200 bg-slate-50/60 hover:border-blue-300 hover:bg-white'
                }`}
              >
                <div>
                  <div className="flex items-center justify-between gap-2">
                    <span
                      className={`rounded-md border px-2 py-0.5 text-[10px] font-bold uppercase ${stage.badgeClass}`}
                    >
                      {stage.step}
                    </span>
                    <div
                      className={`flex h-7 w-7 items-center justify-center rounded-lg bg-gradient-to-br text-white shadow-2xs ${stage.accent}`}
                    >
                      <StageIcon className="h-3.5 w-3.5" />
                    </div>
                  </div>
                  <h3 className="mt-2.5 text-[13px] font-bold text-slate-900">
                    {stage.title}
                  </h3>
                  <p className="mt-1 text-xs leading-relaxed text-slate-600">
                    {stage.shortDesc}
                  </p>
                </div>

                <span
                  className={`mt-2.5 inline-flex items-center gap-1 text-[11px] font-semibold ${
                    isSelected ? 'text-blue-700' : 'text-slate-500 group-hover:text-blue-600'
                  }`}
                >
                  {isSelected ? 'Viewing Details' : 'Inspect'}
                  <ArrowRight className="h-3 w-3" />
                </span>
              </button>

              {idx < ALGORITHM_STAGES.length - 1 ? (
                <div className="hidden items-center justify-center text-slate-300 xl:flex">
                  <ArrowRight className="h-3.5 w-3.5 shrink-0" />
                </div>
              ) : null}
            </div>
          );
        })}
      </div>

      {/* Selected Stage Deep-Dive */}
      <div className="rounded-xl border border-blue-200/80 bg-gradient-to-r from-slate-50 via-blue-50/35 to-indigo-50/35 p-4 sm:p-5">
        <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
          <div className="space-y-2.5 lg:max-w-2xl">
            <div className="flex items-center gap-2.5">
              <div
                className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br text-white shadow-xs ${activeStage.accent}`}
              >
                <ActiveIcon className="h-4.5 w-4.5" />
              </div>
              <div>
                <p className="text-[11px] font-bold uppercase tracking-wider text-blue-700">
                  {activeStage.step} Details
                </p>
                <h3 className="text-base font-bold text-slate-900">
                  {activeStage.title}
                </h3>
              </div>
            </div>

            <p className="text-[13px] leading-relaxed text-slate-700 sm:text-sm">
              {activeStage.summary}
            </p>

            <ul className="space-y-1.5 text-xs text-slate-700 sm:text-[13px]">
              {activeStage.rules.map((rule) => (
                <li key={rule} className="flex items-start gap-2">
                  <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-600" />
                  <span className="leading-relaxed">{rule}</span>
                </li>
              ))}
            </ul>
          </div>

          <div className="grid shrink-0 grid-cols-1 gap-3 sm:grid-cols-2 lg:w-80 lg:grid-cols-1">
            <div className="rounded-xl border border-slate-200 bg-white p-3.5">
              <p className="text-[11px] font-bold uppercase tracking-wide text-slate-500">
                Inputs Evaluated
              </p>
              <div className="mt-1.5 flex flex-wrap gap-1.5">
                {activeStage.inputs.map((inp) => (
                  <span
                    key={inp}
                    className="rounded-md border border-slate-200 bg-slate-50 px-2 py-0.5 text-[11px] font-medium text-slate-700"
                  >
                    {inp}
                  </span>
                ))}
              </div>
            </div>

            <div className="rounded-xl border border-emerald-200 bg-emerald-50/45 p-3.5">
              <p className="text-[11px] font-bold uppercase tracking-wide text-emerald-800">
                Stage Output
              </p>
              <div className="mt-1.5 flex flex-wrap gap-1.5">
                {activeStage.outputs.map((out) => (
                  <span
                    key={out}
                    className="rounded-md border border-emerald-200 bg-white px-2 py-0.5 text-[11px] font-semibold text-emerald-800"
                  >
                    {out}
                  </span>
                ))}
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Concrete Side-by-Side Example */}
      <div className="rounded-xl border border-amber-200/80 bg-gradient-to-br from-amber-50/50 via-white to-sky-50/45 p-4 sm:p-5">
        <div className="flex items-start gap-2.5">
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-amber-100 text-amber-700">
            <Lightbulb className="h-4 w-4" />
          </div>
          <div className="space-y-0.5">
            <h4 className="text-sm font-bold text-slate-900">
              Example: Why Global Matching Eliminates Preventable Shortages
            </h4>
            <p className="text-xs leading-relaxed text-slate-600 sm:text-[13px]">
              Suppose a shift needs <strong>1 Chat Support</strong> and <strong>1 Claims Review</strong> agent.{' '}
              <strong>Riya</strong> is cross-trained on both, while <strong>Aman</strong> handles Chat only.
            </p>
          </div>
        </div>

        <div className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-2">
          <div className="rounded-xl border border-rose-200 bg-rose-50/55 p-3.5">
            <div className="flex items-center gap-1.5 text-xs font-bold text-rose-900">
              <XCircle className="h-4 w-4 text-rose-600" />
              <span>Without Global Matching</span>
            </div>
            <p className="mt-1.5 text-xs leading-relaxed text-rose-950/90">
              Chat picks <strong>Riya</strong> first. Claims then checks remaining candidates, but Aman is only qualified for Chat—leaving Claims <strong>1 agent short</strong> despite enough staff.
            </p>
          </div>

          <div className="rounded-xl border border-emerald-200 bg-emerald-50/55 p-3.5">
            <div className="flex items-center gap-1.5 text-xs font-bold text-emerald-900">
              <ShieldCheck className="h-4 w-4 text-emerald-600" />
              <span>With Smart Roster Matching</span>
            </div>
            <p className="mt-1.5 text-xs leading-relaxed text-emerald-950/90">
              The engine evaluates both queues together, assigns <strong>Aman -&gt; Chat Support</strong> and routes <strong>Riya -&gt; Claims Review</strong> for <strong>100% fill across both teams</strong>.
            </p>
          </div>
        </div>
      </div>
    </section>
  );
}

export default AlgorithmFlowDiagram;
