import { ArrowRight, Calendar, RefreshCw } from 'lucide-react';
import { Link } from 'react-router-dom';
import { formatRosterMonthName } from '../../utils/rosterUtils';

const ROSTER_STATUS_STYLES = {
  Draft: 'border-amber-200 bg-amber-50 text-amber-800',
  'Pending Pod Approval': 'border-sky-200 bg-sky-50 text-sky-800',
  'Pending Ops Approval': 'border-indigo-200 bg-indigo-50 text-indigo-800',
  Approved: 'border-teal-200 bg-teal-50 text-teal-800',
  Published: 'border-emerald-200 bg-emerald-50 text-emerald-700',
  Finalised: 'border-blue-200 bg-blue-50 text-blue-700',
  Archived: 'border-slate-200 bg-slate-100 text-slate-700',
};

function DashboardControls({
  rosters,
  loadingRosters,
  selectedRosterId,
  selectedRosterMeta,
  onRosterSelect,
  onRefresh,
  loading,
}) {
  const periodTitle = selectedRosterMeta
    ? `${formatRosterMonthName(selectedRosterMeta.month)} ${selectedRosterMeta.year}`
    : 'No Roster Selected';

  const statusBadgeClass = selectedRosterMeta?.roster_status
    ? ROSTER_STATUS_STYLES[selectedRosterMeta.roster_status] ||
      'border-slate-200 bg-slate-100 text-slate-700'
    : '';

  return (
    <section
      aria-label="Roster summary selection"
      className="relative overflow-hidden rounded-2xl border border-slate-200/90 bg-gradient-to-br from-white via-sky-50/35 to-indigo-50/50 p-5 shadow-xs sm:p-6"
    >
      <div className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
        <div className="space-y-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 rounded-full border border-blue-200 bg-blue-50 px-2.5 py-0.5 text-xs font-semibold text-blue-700">
              <Calendar
                className="h-3.5 w-3.5 text-blue-600"
                aria-hidden="true"
              />
              Roster Operations Summary
            </span>

            {selectedRosterMeta && (
              <>
                <span className="inline-flex items-center rounded-full border border-indigo-200/80 bg-indigo-50/80 px-2.5 py-0.5 font-mono text-xs font-medium text-indigo-800 tabular-nums">
                  Roster #{selectedRosterMeta.roster_id} · v
                  {selectedRosterMeta.version}
                </span>
                <span
                  className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-semibold ${statusBadgeClass}`}
                >
                  {selectedRosterMeta.roster_status}
                </span>
              </>
            )}
          </div>

          <h2 className="text-xl font-bold tracking-tight text-slate-900 sm:text-2xl">
            Operations Overview —{' '}
            <span className="bg-gradient-to-r from-blue-700 via-indigo-600 to-sky-600 bg-clip-text text-transparent">
              {periodTitle}
            </span>
          </h2>
          <p className="text-sm text-slate-600">
            Inspect required staffing, saved Working assignments, shortages, and
            process coverage for any existing roster.
          </p>
        </div>

        <div className="flex flex-wrap items-end gap-3">
          <div className="min-w-[260px] flex-1 sm:flex-initial">
            <label
              htmlFor="dashboard-roster-select"
              className="mb-1.5 block text-xs font-bold tracking-wide text-blue-800 uppercase"
            >
              Available Roster
            </label>
            <select
              id="dashboard-roster-select"
              value={selectedRosterId ? String(selectedRosterId) : ''}
              onChange={(event) =>
                onRosterSelect(
                  event.target.value ? Number(event.target.value) : null
                )
              }
              disabled={loadingRosters || rosters.length === 0}
              className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-900 shadow-2xs transition focus:border-blue-600 focus:ring-2 focus:ring-blue-500/20 focus:outline-none disabled:cursor-not-allowed disabled:bg-slate-50"
            >
              {rosters.length === 0 ? (
                <option value="">
                  {loadingRosters
                    ? 'Loading available rosters...'
                    : 'No rosters created yet'}
                </option>
              ) : (
                rosters.map((item) => (
                  <option key={item.roster_id} value={String(item.roster_id)}>
                    {`Roster #${item.roster_id} — ${formatRosterMonthName(item.month)} ${item.year} (v${item.version} · ${item.roster_status})`}
                  </option>
                ))
              )}
            </select>
          </div>

          <button
            type="button"
            onClick={onRefresh}
            disabled={loading || loadingRosters}
            className="inline-flex cursor-pointer items-center gap-2 rounded-xl bg-gradient-to-r from-blue-600 to-indigo-600 px-4 py-2 text-sm font-semibold text-white shadow-xs shadow-blue-600/25 transition-all hover:from-blue-700 hover:to-indigo-700 disabled:cursor-not-allowed disabled:opacity-60"
          >
            <RefreshCw
              className={['h-4 w-4', loading || loadingRosters ? 'animate-spin' : ''].join(' ')}
              aria-hidden="true"
            />
            <span>{loading || loadingRosters ? 'Loading...' : 'Refresh'}</span>
          </button>

          <Link
            to={
              selectedRosterId
                ? `/roster-management?roster_id=${selectedRosterId}`
                : '/roster-management'
            }
            className="inline-flex items-center gap-1.5 rounded-xl border border-sky-200 bg-sky-50 px-3.5 py-2 text-sm font-semibold text-sky-800 transition-colors hover:bg-sky-100"
          >
            <span>Manage Rosters</span>
            <ArrowRight className="h-4 w-4" aria-hidden="true" />
          </Link>
        </div>
      </div>
    </section>
  );
}

export default DashboardControls;
