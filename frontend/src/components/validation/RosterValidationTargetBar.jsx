import { Hash, Lock, RefreshCw, Search, ShieldCheck, X } from 'lucide-react';
import { formatRosterMonthName } from '../../utils/rosterUtils';

const ROSTER_STATUS_STYLES = {
  Draft: 'border-amber-200 bg-amber-50 text-amber-800',
  Published: 'border-emerald-200 bg-emerald-50 text-emerald-700',
  Finalised: 'border-blue-200 bg-blue-50 text-blue-700',
  Archived: 'border-slate-200 bg-slate-100 text-slate-700',
};

function RosterValidationTargetBar({
  rosters = [],
  loadingRosters = false,
  rosterIdInput,
  validationError,
  loadedRoster,
  hasCommittedRoster,
  loading,
  disabled,
  onRosterIdChange,
  onSelectRosterFromList,
  onSubmitRoster,
  onClearRoster,
  onRefresh,
}) {
  const handleFormSubmit = (event) => {
    event.preventDefault();
    onSubmitRoster();
  };

  const statusBadgeClass = loadedRoster?.roster_status
    ? ROSTER_STATUS_STYLES[loadedRoster.roster_status] ||
      'border-slate-200 bg-slate-100 text-slate-700'
    : '';

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
      <div className="flex flex-col gap-4 xl:flex-row xl:items-end xl:justify-between">
        <div>
          <div className="flex items-center gap-2">
            <ShieldCheck className="h-5 w-5 text-blue-600" />
            <h2 className="text-base font-bold text-slate-900">
              Target Roster Selection
            </h2>
          </div>
          <p className="mt-1 text-sm text-slate-600">
            Enter a numeric Roster ID to verify its status and period before
            running deliberate daily or monthly validation.
          </p>
        </div>

        <form
          onSubmit={handleFormSubmit}
          className="flex flex-wrap items-end gap-3"
          noValidate
        >
          <div className="flex flex-col gap-1.5">
            <label
              htmlFor="validation-roster-dropdown"
              className="text-xs font-semibold uppercase tracking-wide text-slate-500"
            >
              Available Roster
            </label>
            <select
              id="validation-roster-dropdown"
              value={
                rosters.some((r) => String(r.roster_id) === String(rosterIdInput))
                  ? String(rosterIdInput)
                  : ''
              }
              onChange={(event) => onSelectRosterFromList?.(event.target.value)}
              disabled={loading || disabled || loadingRosters}
              className="h-10 min-w-56 rounded-lg border border-slate-200 bg-white px-3 text-sm font-medium text-slate-800 outline-none transition focus:border-blue-600 focus:ring-2 focus:ring-blue-100 disabled:cursor-not-allowed disabled:bg-slate-50"
            >
              <option value="">
                {loadingRosters ? 'Loading rosters...' : 'Select a roster...'}
              </option>
              {rosters.map((item) => (
                <option key={item.roster_id} value={String(item.roster_id)}>
                  {`#${item.roster_id} — ${formatRosterMonthName(item.month)} ${item.year} (v${item.version} · ${item.roster_status})`}
                </option>
              ))}
            </select>
          </div>

          <div className="flex flex-col gap-1.5">
            <label
              htmlFor="validation-roster-id"
              className="text-xs font-semibold uppercase tracking-wide text-slate-500"
            >
              Or Roster ID
            </label>
            <div className="relative">
              <Hash className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
              <input
                id="validation-roster-id"
                type="number"
                min={1}
                step={1}
                placeholder="Enter ID"
                value={rosterIdInput}
                onChange={(event) => onRosterIdChange(event.target.value)}
                disabled={loading || disabled}
                className="h-10 w-40 rounded-lg border border-slate-200 bg-white pl-9 pr-3 text-sm font-medium text-slate-800 tabular-nums outline-none transition focus:border-blue-600 focus:ring-2 focus:ring-blue-100 disabled:cursor-not-allowed disabled:bg-slate-50"
              />
            </div>
          </div>

          <button
            type="submit"
            disabled={loading || disabled}
            className="inline-flex h-10 cursor-pointer items-center gap-2 rounded-xl bg-gradient-to-r from-blue-600 to-indigo-600 px-4 text-sm font-semibold text-white shadow-xs transition hover:from-blue-700 hover:to-indigo-700 disabled:cursor-not-allowed disabled:opacity-60"
          >
            <Search className="h-4 w-4" />
            <span>{loading ? 'Loading...' : 'Load Roster'}</span>
          </button>

          <button
            type="button"
            onClick={onClearRoster}
            disabled={loading || disabled || (!rosterIdInput && !hasCommittedRoster)}
            className="inline-flex h-10 cursor-pointer items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3.5 text-sm font-medium text-slate-700 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <X className="h-4 w-4" />
            <span>Clear</span>
          </button>

          <button
            type="button"
            onClick={onRefresh}
            disabled={loading || disabled || !hasCommittedRoster}
            className="inline-flex h-10 cursor-pointer items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3.5 text-sm font-medium text-slate-700 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} />
            <span>Refresh Status</span>
          </button>
        </form>
      </div>

      {validationError && (
        <div
          role="alert"
          className="mt-3 rounded-lg border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs font-medium text-rose-700"
        >
          {validationError}
        </div>
      )}

      {loadedRoster && (
        <div className="mt-4 flex flex-col gap-3 border-t border-slate-100 pt-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex flex-wrap items-center gap-2.5 text-xs">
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
            <span className="inline-flex items-center rounded-full border border-slate-200 bg-white px-2.5 py-1 font-medium text-slate-700 tabular-nums">
              Saved Entries: {loadedRoster.total_count}
            </span>
          </div>

          {loadedRoster.roster_status !== 'Draft' && (
            <div className="inline-flex items-center gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-1.5 text-xs font-medium text-amber-900">
              <Lock className="h-3.5 w-3.5 shrink-0 text-amber-700" />
              <span>
                Validation is restricted to Draft rosters.{' '}
                {loadedRoster.roster_status} rosters cannot be validated.
              </span>
            </div>
          )}
        </div>
      )}
    </section>
  );
}

export default RosterValidationTargetBar;
