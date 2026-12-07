import { useState } from 'react';
import { Calendar, CalendarDays, Info, Link2 } from 'lucide-react';
import HolidayBrandLinksSection from './HolidayBrandLinksSection';
import HolidayCalendarsSection from './HolidayCalendarsSection';
import HolidayDatesSection from './HolidayDatesSection';

const HOLIDAY_SUB_VIEWS = [
  { id: 'dates', label: 'Holiday Dates', icon: CalendarDays },
  { id: 'calendars', label: 'Holiday Calendars', icon: Calendar },
  { id: 'brands', label: 'Brand Assignments', icon: Link2 },
];

function PublicHolidaysTab() {
  const [subView, setSubView] = useState('dates');

  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-3 rounded-xl border border-sky-200/80 bg-gradient-to-r from-sky-50/60 to-blue-50/50 px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-start gap-2.5 text-xs text-slate-700">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-blue-600" />
          <p className="leading-relaxed">
            Eligibility and validation checks mark a date as a public holiday
            for a process&apos;s brand whenever an <strong>Active</strong>{' '}
            calendar has a matching holiday date and an active{' '}
            <strong>Brand Calendar Assignment</strong> window.
          </p>
        </div>

        <div
          role="tablist"
          aria-label="Public holiday management sections"
          className="flex shrink-0 flex-wrap gap-1 rounded-xl border border-slate-200 bg-white p-1"
        >
          {HOLIDAY_SUB_VIEWS.map((view) => {
            const Icon = view.icon;
            const selected = subView === view.id;
            return (
              <button
                key={view.id}
                type="button"
                role="tab"
                aria-selected={selected}
                onClick={() => setSubView(view.id)}
                className={`inline-flex cursor-pointer items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                  selected
                    ? 'bg-gradient-to-r from-blue-600 to-indigo-600 text-white shadow-xs'
                    : 'text-slate-600 hover:bg-slate-50 hover:text-blue-700'
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                <span>{view.label}</span>
              </button>
            );
          })}
        </div>
      </div>

      {subView === 'dates' ? (
        <HolidayDatesSection
          onOpenCalendars={() => setSubView('calendars')}
        />
      ) : null}
      {subView === 'calendars' ? <HolidayCalendarsSection /> : null}
      {subView === 'brands' ? (
        <HolidayBrandLinksSection
          onOpenCalendars={() => setSubView('calendars')}
        />
      ) : null}
    </div>
  );
}

export default PublicHolidaysTab;
