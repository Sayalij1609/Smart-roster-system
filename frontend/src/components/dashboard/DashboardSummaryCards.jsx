import {
  AlertTriangle,
  CalendarDays,
  CheckCircle2,
  Layers,
  UserCheck,
  Users,
} from 'lucide-react';

const CARD_THEMES = {
  blue: {
    border: 'border-blue-200/80 bg-white',
    bar: 'from-blue-600 to-sky-400',
    icon: 'border-blue-200 bg-blue-50 text-blue-600',
    label: 'text-blue-700',
    value: 'text-slate-900',
  },
  indigo: {
    border: 'border-indigo-200/80 bg-white',
    bar: 'from-indigo-600 to-blue-500',
    icon: 'border-indigo-200 bg-indigo-50 text-indigo-600',
    label: 'text-indigo-700',
    value: 'text-indigo-950',
  },
  sky: {
    border: 'border-sky-200/80 bg-white',
    bar: 'from-sky-500 to-cyan-400',
    icon: 'border-sky-200 bg-sky-50 text-sky-600',
    label: 'text-sky-700',
    value: 'text-sky-900',
  },
  teal: {
    border: 'border-teal-200/80 bg-white',
    bar: 'from-teal-500 to-emerald-400',
    icon: 'border-teal-200 bg-teal-50 text-teal-600',
    label: 'text-teal-700',
    value: 'text-teal-800',
  },
  rose: {
    border: 'border-rose-300/90 bg-white',
    bar: 'from-rose-500 to-orange-400',
    icon: 'border-rose-200 bg-rose-50 text-rose-600',
    label: 'text-rose-700',
    value: 'text-rose-700',
  },
  amber: {
    border: 'border-amber-300/90 bg-white',
    bar: 'from-amber-500 to-orange-400',
    icon: 'border-amber-200 bg-amber-50 text-amber-600',
    label: 'text-amber-700',
    value: 'text-amber-700',
  },
  emerald: {
    border: 'border-emerald-200/90 bg-white',
    bar: 'from-emerald-500 to-teal-400',
    icon: 'border-emerald-200 bg-emerald-50 text-emerald-600',
    label: 'text-emerald-700',
    value: 'text-emerald-700',
  },
};

function DashboardSummaryCards({ summary }) {
  const totalOperationalDays = Number(summary?.total_operational_days ?? 0);
  const totalDays = Number(summary?.total_days ?? 0);
  const totalProcesses = Number(summary?.total_processes ?? 0);
  const totalProcessDays = Number(summary?.total_process_days ?? 0);
  const totalRequiredStaff = Number(summary?.total_required_staff ?? 0);
  const totalAssignedStaff = Number(summary?.total_assigned_staff ?? 0);
  const totalShortage = Number(summary?.total_shortage ?? 0);
  const totalEntries = Number(summary?.total_entries ?? 0);
  const totalWorkingEntries = Number(summary?.total_working_entries ?? 0);
  const isFullyStaffed = Boolean(summary?.is_fully_staffed);
  const fullyStaffedProcessDays = Number(summary?.fully_staffed_process_days ?? 0);

  const cards = [
    {
      label: 'Total Operational Days',
      value: `${totalOperationalDays} / ${totalDays}`,
      subtext: 'Operational calendar days in roster month',
      icon: CalendarDays,
      theme: 'blue',
    },
    {
      label: 'Total Processes',
      value: `${totalProcesses}`,
      subtext: `${totalProcessDays} operational process-days`,
      icon: Layers,
      theme: 'indigo',
    },
    {
      label: 'Required Staffing',
      value: `${totalRequiredStaff}`,
      subtext: 'Total operational staff slots required',
      icon: Users,
      theme: 'sky',
    },
    {
      label: 'Assigned Staffing',
      value: `${totalAssignedStaff}`,
      subtext: `${totalWorkingEntries} Working entries (${totalEntries} total entries)`,
      icon: UserCheck,
      theme: 'teal',
    },
    {
      label: 'Staffing Shortage',
      value: `${totalShortage}`,
      subtext:
        totalShortage === 0
          ? 'No unfilled staffing slots'
          : 'Unfilled staffing slots',
      icon: AlertTriangle,
      theme: totalShortage > 0 ? 'rose' : 'emerald',
    },
    {
      label: 'Fully Staffed Process-Days',
      value:
        totalProcessDays > 0
          ? `${fullyStaffedProcessDays} / ${totalProcessDays}`
          : '0 / 0',
      subtext: isFullyStaffed
        ? totalProcessDays > 0
          ? 'All operational process-days staffed'
          : 'No operational process-days scheduled'
        : 'Shortages remain across operational days',
      icon: isFullyStaffed ? CheckCircle2 : AlertTriangle,
      theme: isFullyStaffed ? 'emerald' : 'amber',
    },
  ];

  return (
    <section aria-label="Roster staffing summary metrics">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {cards.map((card) => {
          const Icon = card.icon;
          const style = CARD_THEMES[card.theme] || CARD_THEMES.blue;

          return (
            <div
              key={card.label}
              className={`relative flex h-full flex-col justify-between overflow-hidden rounded-2xl border p-5 shadow-xs transition-all duration-200 hover:-translate-y-0.5 hover:shadow-md ${style.border}`}
            >
              <div
                className={`absolute inset-x-0 top-0 h-1 bg-gradient-to-r ${style.bar}`}
                aria-hidden="true"
              />
              <div className="flex items-start justify-between gap-4 pt-1">
                <div className="min-w-0 space-y-2">
                  <p
                    className={`text-[11px] font-bold tracking-wider uppercase ${style.label}`}
                  >
                    {card.label}
                  </p>
                  <p
                    className={`font-mono text-2xl font-bold tracking-tight tabular-nums sm:text-3xl ${style.value}`}
                  >
                    {card.value}
                  </p>
                </div>

                <div
                  className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border shadow-2xs ${style.icon}`}
                >
                  <Icon className="h-5 w-5" aria-hidden="true" />
                </div>
              </div>

              <p className="mt-3 border-t border-slate-100 pt-2.5 text-xs leading-relaxed text-slate-600">
                {card.subtext}
              </p>
            </div>
          );
        })}
      </div>
    </section>
  );
}

export default DashboardSummaryCards;
