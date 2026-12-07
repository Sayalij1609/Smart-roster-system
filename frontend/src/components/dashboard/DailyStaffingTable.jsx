import { Fragment, useState } from 'react';
import { ChevronDown, ChevronRight } from 'lucide-react';

function formatWeekday(dateString) {
  const parts = String(dateString || '').split('-').map(Number);
  if (parts.length !== 3 || parts.some(Number.isNaN)) {
    return '';
  }
  const [y, m, d] = parts;
  const dt = new Date(Date.UTC(y, m - 1, d));
  return dt.toLocaleDateString('en-US', { weekday: 'short', timeZone: 'UTC' });
}

function DailyStaffingTable({
  dailyRosters,
  assignedColumnLabel = 'Assigned Working Employees',
  emptyAssignedText = 'No working employees assigned',
}) {
  const [expandedDates, setExpandedDates] = useState({});
  const [dayFilter, setDayFilter] = useState('all');

  const safeRows = Array.isArray(dailyRosters) ? dailyRosters : [];
  const filteredRows = safeRows.filter((day) => {
    if (dayFilter === 'operational') {
      return Boolean(day.is_operational_day);
    }
    if (dayFilter === 'shortage') {
      return Boolean(day.is_operational_day) && Number(day.total_shortage ?? 0) > 0;
    }
    return true;
  });

  const toggleDate = (dateKey) => {
    setExpandedDates((prev) => ({
      ...prev,
      [dateKey]: !prev[dateKey],
    }));
  };

  return (
    <section
      aria-label="Daily staffing overview"
      className="overflow-hidden rounded-2xl border border-slate-200/90 bg-white shadow-xs"
    >
      <div className="flex flex-col gap-3 border-b border-slate-200 bg-gradient-to-r from-white to-sky-50/40 px-5 py-4 lg:flex-row lg:items-center lg:justify-between sm:px-6">
        <div>
          <h3 className="text-base font-bold text-slate-900">
            Daily Staffing Overview
          </h3>
          <p className="mt-0.5 text-xs text-slate-600">
            Click an operational date row to inspect process-level staffing requirements
            and assigned Working employees.
          </p>
        </div>

        <div className="inline-flex shrink-0 self-start rounded-xl border border-slate-200 bg-slate-100/80 p-1 lg:self-auto">
          {[
            { id: 'all', label: `All Days (${safeRows.length})` },
            {
              id: 'operational',
              label: `Operational (${safeRows.filter((d) => d.is_operational_day).length})`,
            },
            {
              id: 'shortage',
              label: `Shortage (${safeRows.filter((d) => d.is_operational_day && Number(d.total_shortage) > 0).length})`,
            },
          ].map((tab) => {
            const active = dayFilter === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => setDayFilter(tab.id)}
                className={[
                  'inline-flex h-8 cursor-pointer items-center whitespace-nowrap rounded-lg px-3 text-xs font-semibold transition-colors',
                  active
                    ? 'bg-gradient-to-r from-blue-600 to-indigo-600 text-white shadow-2xs'
                    : 'text-slate-600 hover:text-blue-700',
                ].join(' ')}
              >
                {tab.label}
              </button>
            );
          })}
        </div>
      </div>

      <div className="overflow-x-auto">
        <table className="min-w-full divide-y divide-slate-200 text-left text-sm">
          <thead className="bg-slate-50/90">
            <tr>
              <th className="w-12 px-4 py-3.5 text-xs font-semibold text-slate-600 uppercase">
                <span className="sr-only">Expand</span>
              </th>
              <th className="whitespace-nowrap px-4 py-3.5 text-xs font-semibold text-slate-600 uppercase">
                Date
              </th>
              <th className="whitespace-nowrap px-4 py-3.5 text-center text-xs font-semibold text-slate-600 uppercase">
                Operational Day
              </th>
              <th className="whitespace-nowrap px-4 py-3.5 text-right text-xs font-semibold text-slate-600 uppercase">
                Required Staff
              </th>
              <th className="whitespace-nowrap px-4 py-3.5 text-right text-xs font-semibold text-slate-600 uppercase">
                Assigned Staff
              </th>
              <th className="whitespace-nowrap px-4 py-3.5 text-right text-xs font-semibold text-slate-600 uppercase">
                Shortage
              </th>
              <th className="whitespace-nowrap px-5 py-3.5 text-right text-xs font-semibold text-slate-600 uppercase">
                Staffing Status
              </th>
            </tr>
          </thead>

          <tbody className="divide-y divide-slate-200 bg-white">
            {filteredRows.length === 0 ? (
              <tr>
                <td
                  colSpan={7}
                  className="px-4 py-8 text-center text-sm text-slate-500"
                >
                  No dates match the selected filter.
                </td>
              </tr>
            ) : (
              filteredRows.map((day) => {
                const isOp = Boolean(day.is_operational_day);
                const shortage = Number(day.total_shortage ?? 0);
                const processes = Array.isArray(day.processes) ? day.processes : [];
                const canExpand = isOp && processes.length > 0;
                const isExpanded = Boolean(expandedDates[day.date]);
                const weekday = formatWeekday(day.date);

                let statusBadge = (
                  <span className="inline-flex rounded-full border border-slate-200 bg-slate-50 px-2.5 py-0.5 text-xs font-medium text-slate-600">
                    Non-Operational
                  </span>
                );
                if (isOp && shortage === 0) {
                  statusBadge = (
                    <span className="inline-flex rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-0.5 text-xs font-semibold text-emerald-700">
                      Fully Staffed
                    </span>
                  );
                } else if (isOp && shortage > 0) {
                  statusBadge = (
                    <span className="inline-flex rounded-full border border-rose-200 bg-rose-50 px-2.5 py-0.5 text-xs font-semibold text-rose-700">
                      Shortage
                    </span>
                  );
                }

                return (
                  <Fragment key={day.date}>
                    <tr
                      onClick={canExpand ? () => toggleDate(day.date) : undefined}
                      className={[
                        isOp ? 'bg-white' : 'bg-slate-50/40 text-slate-500',
                        canExpand
                          ? 'cursor-pointer transition-colors hover:bg-blue-50/45'
                          : '',
                      ].join(' ')}
                    >
                      <td className="px-4 py-3 text-slate-400">
                        {canExpand ? (
                          <button
                            type="button"
                            onClick={(event) => {
                              event.stopPropagation();
                              toggleDate(day.date);
                            }}
                            aria-expanded={isExpanded}
                            aria-label={`${isExpanded ? 'Collapse' : 'Expand'} processes for ${day.date}`}
                            className="inline-flex h-6 w-6 items-center justify-center rounded text-slate-500 hover:bg-blue-100 hover:text-blue-700"
                          >
                            {isExpanded ? (
                              <ChevronDown className="h-4 w-4" aria-hidden="true" />
                            ) : (
                              <ChevronRight className="h-4 w-4" aria-hidden="true" />
                            )}
                          </button>
                        ) : null}
                      </td>

                      <td className="whitespace-nowrap px-4 py-3 font-medium text-slate-900">
                        <span className="font-mono text-xs sm:text-sm">{day.date}</span>
                        {weekday && (
                          <span className="ml-2 text-xs font-semibold text-indigo-600">
                            {weekday}
                          </span>
                        )}
                      </td>

                      <td className="whitespace-nowrap px-4 py-3.5 text-center">
                        {isOp ? (
                          <span className="inline-flex rounded-md border border-sky-200 bg-sky-50 px-2.5 py-0.5 text-xs font-semibold text-sky-700">
                            Yes ({processes.length})
                          </span>
                        ) : (
                          <span className="text-xs font-medium text-slate-400">No</span>
                        )}
                      </td>

                      <td className="whitespace-nowrap px-4 py-3.5 text-right font-medium text-sky-700 tabular-nums">
                        {day.total_required_staff}
                      </td>

                      <td className="whitespace-nowrap px-4 py-3.5 text-right font-medium text-teal-700 tabular-nums">
                        {day.total_assigned_staff}
                      </td>

                      <td
                        className={[
                          'whitespace-nowrap px-4 py-3.5 text-right font-semibold tabular-nums',
                          isOp && shortage > 0
                            ? 'text-rose-600'
                            : 'text-slate-700',
                        ].join(' ')}
                      >
                        {day.total_shortage}
                      </td>

                      <td className="whitespace-nowrap px-5 py-3.5 text-right">{statusBadge}</td>
                    </tr>

                    {isExpanded && canExpand && (
                      <tr className="bg-blue-50/30">
                        <td colSpan={7} className="px-6 py-4 sm:px-8">
                          <div className="space-y-2.5">
                            <p className="text-xs font-bold tracking-wide text-blue-700 uppercase">
                              Process Breakdown — {day.date}
                            </p>
                            <div className="overflow-x-auto rounded-xl border border-blue-200/80 bg-white shadow-2xs">
                              <table className="min-w-full divide-y divide-slate-200 text-xs">
                                <thead className="bg-slate-50">
                                  <tr>
                                    <th className="px-4 py-2.5 font-semibold text-slate-600 uppercase">
                                      Process
                                    </th>
                                    <th className="px-4 py-2.5 text-right font-semibold text-slate-600 uppercase">
                                      Required
                                    </th>
                                    <th className="px-4 py-2.5 text-right font-semibold text-slate-600 uppercase">
                                      Assigned
                                    </th>
                                    <th className="px-4 py-2.5 text-right font-semibold text-slate-600 uppercase">
                                      Shortage
                                    </th>
                                    <th className="px-4 py-2.5 font-semibold text-slate-600 uppercase">
                                      Status
                                    </th>
                                    <th className="px-4 py-2.5 font-semibold text-slate-600 uppercase">
                                      {assignedColumnLabel}
                                    </th>
                                  </tr>
                                </thead>
                                <tbody className="divide-y divide-slate-200">
                                  {processes.map((proc) => {
                                    const procShortage = Number(proc.shortage ?? 0);
                                    const assignedList = Array.isArray(
                                      proc.assigned_employees
                                    )
                                      ? proc.assigned_employees
                                      : [];

                                    return (
                                      <tr key={proc.process_id}>
                                        <td className="whitespace-nowrap px-4 py-2.5 font-medium text-slate-900">
                                          {proc.process_name ||
                                            `Process #${proc.process_id}`}
                                        </td>
                                        <td className="whitespace-nowrap px-4 py-2.5 text-right tabular-nums text-slate-700">
                                          {proc.required_staff}
                                        </td>
                                        <td className="whitespace-nowrap px-4 py-2.5 text-right tabular-nums text-slate-700">
                                          {proc.assigned_staff}
                                        </td>
                                        <td
                                          className={[
                                            'whitespace-nowrap px-4 py-2.5 text-right font-semibold tabular-nums',
                                            procShortage > 0
                                              ? 'text-rose-600'
                                              : 'text-emerald-700',
                                          ].join(' ')}
                                        >
                                          {proc.shortage}
                                        </td>
                                        <td className="whitespace-nowrap px-4 py-2.5">
                                          {procShortage === 0 ? (
                                            <span className="inline-flex rounded-full border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-[11px] font-semibold text-emerald-700">
                                              Fully Staffed
                                            </span>
                                          ) : (
                                            <span className="inline-flex rounded-full border border-rose-200 bg-rose-50 px-2 py-0.5 text-[11px] font-semibold text-rose-700">
                                              Shortage
                                            </span>
                                          )}
                                        </td>
                                        <td className="px-4 py-2.5 text-slate-700">
                                          {assignedList.length > 0 ? (
                                            <div className="flex flex-wrap gap-1.5">
                                              {assignedList.map((emp) => (
                                                <span
                                                  key={`${proc.process_id}-${emp.assignment_id}`}
                                                  className="inline-flex rounded-md border border-slate-200 bg-slate-50 px-2 py-0.5 text-[11px] font-medium text-slate-800"
                                                >
                                                  {emp.employee_name}
                                                </span>
                                              ))}
                                            </div>
                                          ) : (
                                            <span className="text-slate-400">
                                              {emptyAssignedText}
                                            </span>
                                          )}
                                        </td>
                                      </tr>
                                    );
                                  })}
                                </tbody>
                              </table>
                            </div>
                          </div>
                        </td>
                      </tr>
                    )}
                  </Fragment>
                );
              })
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export default DailyStaffingTable;
