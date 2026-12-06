import { useSearchParams } from 'react-router-dom';
import {
  Briefcase,
  Building2,
  CalendarDays,
  Database,
  GitBranch,
  Layers,
  Settings2,
} from 'lucide-react';
import AssignmentsTab from '../components/master/AssignmentsTab';
import BrandsTab from '../components/master/BrandsTab';
import PodsTab from '../components/master/PodsTab';
import ProcessesTab from '../components/master/ProcessesTab';
import ProcessRulesTab from '../components/operational/ProcessRulesTab';
import PublicHolidaysTab from '../components/operational/PublicHolidaysTab';

const MASTER_TABS = [
  {
    id: 'brands',
    label: 'Brands',
    icon: Building2,
  },
  {
    id: 'processes',
    label: 'Processes',
    icon: GitBranch,
  },
  {
    id: 'pods',
    label: 'Pods',
    icon: Layers,
  },
  {
    id: 'assignments',
    label: 'Employee Assignments',
    icon: Briefcase,
  },
  {
    id: 'holidays',
    label: 'Public Holidays',
    icon: CalendarDays,
  },
  {
    id: 'process-rules',
    label: 'Staffing Rules',
    icon: Settings2,
  },
];

function MastersPage({ initialTab = null }) {
  const [searchParams, setSearchParams] = useSearchParams();
  const urlTab = searchParams.get('tab');

  const resolvedTab =
    urlTab && MASTER_TABS.some((tab) => tab.id === urlTab)
      ? urlTab
      : initialTab && MASTER_TABS.some((tab) => tab.id === initialTab)
        ? initialTab
        : 'brands';

  const handleSelectTab = (tabId) => {
    setSearchParams({ tab: tabId }, { replace: false });
  };

  return (
    <div className="space-y-6">
      <section className="rounded-2xl border border-slate-200/90 bg-gradient-to-r from-white via-sky-50/30 to-indigo-50/45 px-6 py-5 shadow-xs">
        <div className="flex flex-col gap-4 xl:flex-row xl:items-center xl:justify-between">
          <div className="flex items-start gap-3.5">
            <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border border-blue-200/80 bg-blue-50 text-blue-600 shadow-2xs">
              <Database className="h-5 w-5" />
            </div>
            <div>
              <h2 className="bg-gradient-to-r from-slate-900 via-blue-900 to-indigo-700 bg-clip-text text-xl font-bold tracking-tight text-transparent">
                Master & Operational Setup
              </h2>
              <p className="mt-0.5 text-sm text-slate-600">
                Configure brands, processes, pods, employee assignments, public
                holiday calendars, and weekday process staffing rules.
              </p>
            </div>
          </div>

          <nav
            role="tablist"
            aria-label="Master and operational setup sections"
            className="flex flex-wrap gap-1.5 rounded-xl border border-slate-200/80 bg-slate-100/80 p-1"
          >
            {MASTER_TABS.map((tab) => {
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
                      ? 'bg-gradient-to-r from-blue-600 to-indigo-600 text-white shadow-xs shadow-blue-600/20'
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
        {resolvedTab === 'brands' ? <BrandsTab /> : null}
        {resolvedTab === 'processes' ? <ProcessesTab /> : null}
        {resolvedTab === 'pods' ? <PodsTab /> : null}
        {resolvedTab === 'assignments' ? <AssignmentsTab /> : null}
        {resolvedTab === 'holidays' ? <PublicHolidaysTab /> : null}
        {resolvedTab === 'process-rules' ? <ProcessRulesTab /> : null}
      </div>
    </div>
  );
}

export default MastersPage;
