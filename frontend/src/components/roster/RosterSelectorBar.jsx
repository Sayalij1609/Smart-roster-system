import {
  AlertCircle,
  ArrowLeftRight,
  Calendar,
  Hash,
  Plus,
  RefreshCw,
  Search,
  X,
} from 'lucide-react';
import { formatRosterMonthName } from '../../utils/rosterUtils';

const MONTH_OPTIONS = [
  { value: '', label: 'All Months' },
  { value: 1, label: 'January' },
  { value: 2, label: 'February' },
  { value: 3, label: 'March' },
  { value: 4, label: 'April' },
  { value: 5, label: 'May' },
  { value: 6, label: 'June' },
  { value: 7, label: 'July' },
  { value: 8, label: 'August' },
  { value: 9, label: 'September' },
  { value: 10, label: 'October' },
  { value: 11, label: 'November' },
  { value: 12, label: 'December' },
];

const ROSTER_STATUS_OPTIONS = [
  'Draft',
  'Pending Pod Approval',
  'Pending Ops Approval',
  'Approved',
  'Published',
  'Finalised',
  'Archived',
];

const ROSTER_STATUS_STYLES = {
  Draft: 'border-amber-200 bg-amber-50 text-amber-800',
  'Pending Pod Approval': 'border-sky-200 bg-sky-50 text-sky-800',
  'Pending Ops Approval': 'border-indigo-200 bg-indigo-50 text-indigo-800',
  Approved: 'border-teal-200 bg-teal-50 text-teal-800',
  Published: 'border-emerald-200 bg-emerald-50 text-emerald-700',
  Finalised: 'border-blue-200 bg-blue-50 text-blue-700',
  Archived: 'border-slate-200 bg-slate-100 text-slate-700',
};

function RosterSelectorBar({
  filterMonth,
  filterYear,
  filterStatus,
  rosters,
  loadingRosters,
  rosterListError,
  selectedRosterId,
  rosterIdInput,
  validationError,
  loadedRoster,
  hasCommittedRoster,
  loadingEntries,
  onFilterMonthChange,
  onFilterYearChange,
  onFilterStatusChange,
  onSelectRosterFromDropdown,
  onRosterIdInputChange,
  onSubmitManualRosterId,
  onClearRoster,
  onRefresh,
  onOpenCreateRoster,
  onOpenComparePlans = null,
}) {
  const handleManualSubmit = (event) => {
    event.preventDefault();
    onSubmitManualRosterId();
  };

  const statusBadgeClass = loadedRoster?.roster_status
    ? ROSTER_STATUS_STYLES[loadedRoster.roster_status] ||
      'border-slate-200 bg-slate-100 text-slate-700'
    : '';

  return (
    <section className="rounded-2xl border border-slate-200/90 bg-white p-5 shadow-xs sm:p-6">
      <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
        <div>
          <h2 className="text-base font-semibold text-slate-900">
            Roster Selection &amp; Lifecycle
          </h2>
          <p className="mt-1 text-sm text-slate-600">
            Filter available rosters by period or status, choose one from the
            dropdown, or create a new Draft roster.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          {onOpenComparePlans ? (
            <button
              type="button"
              onClick={onOpenComparePlans}
              disabled={loadingEntries || rosters.length === 0}
              className="inline-flex h-10 shrink-0 cursor-pointer items-center gap-2 rounded-xl border border-indigo-200 bg-white px-4 text-sm font-semibold text-indigo-700 shadow-2xs transition hover:bg-indigo-50 disabled:cursor-not-allowed disabled:opacity-60"
            >
              <ArrowLeftRight className="h-4 w-4 text-indigo-600" />
              <span>Compare Plans</span>
            </button>
          ) : null}

          <button
            type="button"
            onClick={onOpenCreateRoster}
            disabled={loadingEntries}
            className="inline-flex h-10 shrink-0 cursor-pointer items-center gap-2 rounded-xl bg-gradient-to-r from-blue-600 to-indigo-600 px-4 text-sm font-semibold text-white shadow-xs transition hover:from-blue-700 hover:to-indigo-700 disabled:cursor-not-allowed disabled:opacity-60"
          >
            <Plus className="h-4 w-4" />
            <span>Create Draft Roster</span>
          </button>
        </div>
      </div>

      {/* Filter & Dropdown Row */}
      <div className="mt-4 grid grid-cols-1 gap-3 border-t border-slate-100 pt-4 sm:grid-cols-2 lg:grid-cols-12">
        <div className="flex flex-col gap-1.5 lg:col-span-2">
          <label
            htmlFor="roster-list-month"
            className="text-xs font-semibold uppercase tracking-wide text-slate-500"
          >
            Filter Month
          </label>
          <div className="relative">
            <Calendar className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <select
              id="roster-list-month"
              value={filterMonth}
              onChange={(event) => onFilterMonthChange(event.target.value)}
              className="h-10 w-full rounded-lg border border-slate-200 bg-white pl-9 pr-3 text-sm font-medium text-slate-800 outline-none transition focus:border-blue-600 focus:ring-2 focus:ring-blue-100"
            >
              {MONTH_OPTIONS.map((opt) => (
                <option key={String(opt.value)} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="flex flex-col gap-1.5 lg:col-span-2">
          <label
            htmlFor="roster-list-year"
            className="text-xs font-semibold uppercase tracking-wide text-slate-500"
          >
            Filter Year
          </label>
          <input
            id="roster-list-year"
            type="number"
            min={2000}
            max={2100}
            step={1}
            placeholder="All Years"
            value={filterYear}
            onChange={(event) => onFilterYearChange(event.target.value)}
            className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm font-medium text-slate-800 tabular-nums outline-none transition focus:border-blue-600 focus:ring-2 focus:ring-blue-100"
          />
        </div>

        <div className="flex flex-col gap-1.5 lg:col-span-2">
          <label
            htmlFor="roster-list-status"
            className="text-xs font-semibold uppercase tracking-wide text-slate-500"
          >
            Filter Status
          </label>
          <select
            id="roster-list-status"
            value={filterStatus}
            onChange={(event) => onFilterStatusChange(event.target.value)}
            className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm font-medium text-slate-800 outline-none transition focus:border-blue-600 focus:ring-2 focus:ring-blue-100"
          >
            <option value="">All Statuses</option>
            {ROSTER_STATUS_OPTIONS.map((st) => (
              <option key={st} value={st}>
                {st}
              </option>
            ))}
          </select>
        </div>

        <div className="flex flex-col gap-1.5 sm:col-span-2 lg:col-span-3">
          <label
            htmlFor="roster-select-dropdown"
            className="text-xs font-semibold uppercase tracking-wide text-slate-500"
          >
            Select Roster ({loadingRosters ? 'Loading...' : `${rosters.length} found`})
          </label>
          <select
            id="roster-select-dropdown"
            value={selectedRosterId ? String(selectedRosterId) : ''}
            onChange={(event) => onSelectRosterFromDropdown(event.target.value)}
            disabled={loadingRosters || loadingEntries}
            className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm font-medium text-slate-800 outline-none transition focus:border-blue-600 focus:ring-2 focus:ring-blue-100 disabled:cursor-not-allowed disabled:bg-slate-50"
          >
            <option value="">
              {loadingRosters
                ? 'Loading rosters...'
                : rosters.length === 0
                  ? 'No rosters match current filters'
                  : 'Choose a roster...'}
            </option>
            {rosters.map((item) => (
              <option key={item.roster_id} value={String(item.roster_id)}>
                {`Roster #${item.roster_id} — ${formatRosterMonthName(item.month)} ${item.year} (v${item.version} · ${item.roster_status} · ${item.entry_count ?? 0} entries)`}
              </option>
            ))}
          </select>
        </div>

        {/* Manual Roster ID quick-jump fallback + Refresh/Clear */}
        <form
          onSubmit={handleManualSubmit}
          className="flex items-end gap-2 sm:col-span-2 lg:col-span-3"
          noValidate
        >
          <div className="flex min-w-0 flex-1 flex-col gap-1.5">
            <label
              htmlFor="roster-mgmt-id"
              className="text-xs font-semibold uppercase tracking-wide text-slate-500"
            >
              Manual ID
            </label>
            <div className="relative">
              <Hash className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
              <input
                id="roster-mgmt-id"
                type="number"
                min={1}
                step={1}
                placeholder="ID"
                value={rosterIdInput}
                onChange={(event) => onRosterIdInputChange(event.target.value)}
                disabled={loadingEntries}
                className="h-10 w-full rounded-lg border border-slate-200 bg-white pl-7 pr-2 text-sm text-slate-800 tabular-nums outline-none transition focus:border-blue-600 focus:ring-2 focus:ring-blue-100 disabled:cursor-not-allowed disabled:bg-slate-50"
              />
            </div>
          </div>

          <button
            type="submit"
            disabled={loadingEntries}
            title="Load roster by manual ID"
            aria-label="Load roster by manual ID"
            className="inline-flex h-10 shrink-0 cursor-pointer items-center justify-center rounded-lg border border-slate-200 bg-white px-2.5 text-sm font-medium text-slate-700 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <Search className="h-4 w-4" />
          </button>

          <button
            type="button"
            onClick={onRefresh}
            disabled={loadingEntries || loadingRosters}
            title="Refresh roster list and entries"
            aria-label="Refresh roster list and entries"
            className="inline-flex h-10 shrink-0 cursor-pointer items-center justify-center rounded-lg border border-slate-200 bg-white px-2.5 text-sm font-medium text-slate-700 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <RefreshCw
              className={`h-4 w-4 ${loadingEntries || loadingRosters ? 'animate-spin' : ''}`}
            />
          </button>

          <button
            type="button"
            onClick={onClearRoster}
            disabled={loadingEntries || (!rosterIdInput && !hasCommittedRoster)}
            title="Clear active roster selection"
            aria-label="Clear active roster selection"
            className="inline-flex h-10 shrink-0 cursor-pointer items-center justify-center rounded-lg border border-slate-200 bg-white px-2.5 text-sm font-medium text-slate-700 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <X className="h-4 w-4" />
          </button>
        </form>
      </div>

      {rosterListError && (
        <div
          role="alert"
          className="mt-3 flex items-center gap-2 rounded-lg border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs font-medium text-rose-700"
        >
          <AlertCircle className="h-4 w-4 shrink-0" />
          <span>{rosterListError.message}</span>
        </div>
      )}

      {validationError && (
        <div
          role="alert"
          className="mt-3 rounded-lg border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs font-medium text-rose-700"
        >
          {validationError}
        </div>
      )}

      {loadedRoster && (
        <div className="mt-4 flex flex-wrap items-center gap-2.5 border-t border-slate-100 pt-4 text-xs">
          <span className="inline-flex items-center rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 font-semibold text-slate-700 tabular-nums">
            Roster #{loadedRoster.roster_id}
          </span>
          <span className="inline-flex items-center rounded-full border border-slate-200 bg-white px-2.5 py-1 font-medium text-slate-700">
            {formatRosterMonthName(loadedRoster.month)} {loadedRoster.year}
          </span>
          <span className="inline-flex items-center rounded-full border border-slate-200 bg-white px-2.5 py-1 font-medium text-slate-700 tabular-nums">
            Version v{loadedRoster.version}
          </span>
          <span
            className={`inline-flex items-center rounded-full border px-2.5 py-1 font-semibold ${statusBadgeClass}`}
          >
            {loadedRoster.roster_status}
          </span>
        </div>
      )}
    </section>
  );
}

export default RosterSelectorBar;
