import { useSearchParams } from 'react-router-dom';
import { Award, CalendarClock, CalendarOff, HeartHandshake, Users } from 'lucide-react';
import EmployeesManagerPanel from '../components/master/EmployeesManagerPanel';
import AvailabilityTab from '../components/operational/AvailabilityTab';
import CompOffsTab from '../components/operational/CompOffsTab';
import LeavesTab from '../components/operational/LeavesTab';
import PreferencesTab from '../components/operational/PreferencesTab';

const EMPLOYEE_TABS = [
  {
    id: 'directory',
    label: 'Directory',
    icon: Users,
  },
  {
    id: 'availability',
    label: 'Availability & Weekly Offs',
    icon: CalendarClock,
  },
  {
    id: 'preferences',
    label: 'Preferences',
    icon: HeartHandshake,
  },
  {
    id: 'leaves',
    label: 'Leaves',
    icon: CalendarOff,
  },
  {
    id: 'comp-offs',
    label: 'Comp-Offs',
    icon: Award,
  },
];

function EmployeesPage({ initialTab = null }) {
  const [searchParams, setSearchParams] = useSearchParams();
  const urlTab = searchParams.get('tab');

  const resolvedTab =
    urlTab && EMPLOYEE_TABS.some((tab) => tab.id === urlTab)
      ? urlTab
      : initialTab && EMPLOYEE_TABS.some((tab) => tab.id === initialTab)
        ? initialTab
        : 'directory';

  const handleSelectTab = (tabId) => {
    setSearchParams({ tab: tabId }, { replace: false });
  };

  return (
    <div className="space-y-6">
      <section className="rounded-2xl border border-slate-200/90 bg-gradient-to-r from-white via-teal-50/25 to-sky-50/45 px-6 py-5 shadow-xs">
        <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
          <div className="flex items-start gap-3.5">
            <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border border-teal-200/80 bg-teal-50 text-teal-600 shadow-2xs">
              <Users className="h-5 w-5" />
            </div>
            <div>
              <h2 className="bg-gradient-to-r from-slate-900 via-teal-900 to-blue-800 bg-clip-text text-xl font-bold tracking-tight text-transparent">
                Workforce & Availability
              </h2>
              <p className="mt-0.5 text-sm text-slate-600">
                Manage employee directory records, recurring availability & weekly
                offs, leave requests, and comp-off allocations.
              </p>
            </div>
          </div>

          <nav
            role="tablist"
            aria-label="Employee workspace sections"
            className="flex flex-wrap gap-1.5 rounded-xl border border-slate-200/80 bg-slate-100/80 p-1"
          >
            {EMPLOYEE_TABS.map((tab) => {
              const Icon = tab.icon;
              const isSelected = resolvedTab === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  role="tab"
                  aria-selected={isSelected}
                  onClick={() => handleSelectTab(tab.id)}
                  className={`inline-flex cursor-pointer items-center gap-1.5 rounded-lg px-3.5 py-2 text-sm font-semibold transition-all ${
                    isSelected
                      ? 'bg-gradient-to-r from-blue-600 to-teal-600 text-white shadow-xs shadow-blue-600/20'
                      : 'text-slate-600 hover:bg-white hover:text-blue-700'
                  }`}
                >
                  <Icon className="h-4 w-4" />
                  <span>{tab.label}</span>
                </button>
              );
            })}
          </nav>
        </div>
      </section>

      <div role="tabpanel">
        {resolvedTab === 'directory' ? <EmployeesManagerPanel /> : null}
        {resolvedTab === 'availability' ? <AvailabilityTab /> : null}
        {resolvedTab === 'preferences' ? <PreferencesTab /> : null}
        {resolvedTab === 'leaves' ? <LeavesTab /> : null}
        {resolvedTab === 'comp-offs' ? <CompOffsTab /> : null}
      </div>
    </div>
  );
}

export default EmployeesPage;
