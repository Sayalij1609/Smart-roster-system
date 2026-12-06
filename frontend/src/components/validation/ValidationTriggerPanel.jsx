import { Calendar, CalendarRange, Lock, Play, ShieldCheck } from 'lucide-react';
import {
  formatRosterMonthName,
  getMonthDateBounds,
} from '../../utils/rosterUtils';

function ValidationTriggerPanel({
  roster,
  dailyDate,
  validatedBy,
  triggerError,
  validating,
  onDailyDateChange,
  onValidatedByChange,
  onRequestDailyValidation,
  onRequestMonthlyValidation,
}) {
  const isDraft = roster.roster_status === 'Draft';
  const periodLabel = `${formatRosterMonthName(roster.month)} ${roster.year}`;
  const periodBounds = getMonthDateBounds(roster.year, roster.month);

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
      <div className="flex flex-col gap-3 border-b border-slate-100 pb-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <div className="flex items-center gap-2">
            <ShieldCheck className="h-4 w-4 text-blue-600" />
            <h3 className="text-base font-bold text-slate-900">
              Run Roster Validation
            </h3>
          </div>
          <p className="mt-1 text-xs text-slate-600">
            Validation checks entries against eligibility and staffing targets
            without modifying any saved roster entries.
          </p>
        </div>

        <div className="flex flex-col gap-1.5 sm:w-64">
          <label
            htmlFor="validation-actor"
            className="text-xs font-semibold uppercase tracking-wide text-slate-500"
          >
            Validated By <span className="text-slate-400">(Optional)</span>
          </label>
          <input
            id="validation-actor"
            type="text"
            maxLength={100}
            placeholder="e.g. ops_lead"
            value={validatedBy}
            onChange={(event) => onValidatedByChange(event.target.value)}
            disabled={!isDraft || validating}
            className="h-9 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800 outline-none transition focus:border-blue-600 focus:ring-2 focus:ring-blue-100 disabled:cursor-not-allowed disabled:bg-slate-50"
          />
        </div>
      </div>

      {!isDraft && (
        <div className="mt-4 flex items-center gap-2.5 rounded-xl border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-700">
          <Lock className="h-4 w-4 shrink-0 text-slate-500" />
          <span>
            Roster #{roster.roster_id} is{' '}
            <strong className="font-semibold">{roster.roster_status}</strong>.
            Daily and monthly validation actions are disabled because the backend
            only validates <strong className="font-semibold">Draft</strong>{' '}
            rosters.
          </span>
        </div>
      )}

      {triggerError && (
        <div
          role="alert"
          className="mt-4 rounded-lg border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs font-medium text-rose-700"
        >
          {triggerError}
        </div>
      )}

      <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-2">
        {/* Daily Validation Card */}
        <div className="flex flex-col justify-between rounded-xl border border-sky-200/80 bg-gradient-to-br from-white to-sky-50/40 p-4">
          <div>
            <div className="flex items-center gap-2">
              <Calendar className="h-4 w-4 text-sky-600" />
              <h4 className="text-sm font-bold text-slate-900">
                Daily Validation
              </h4>
            </div>
            <p className="mt-1 text-xs text-slate-600">
              Validates all scheduled entries and active operational process
              staffing for one date in {periodLabel}.
            </p>

            <div className="mt-3 flex flex-col gap-1.5">
              <label
                htmlFor="validation-daily-date"
                className="text-xs font-semibold uppercase tracking-wide text-slate-500"
              >
                Target Date
              </label>
              <input
                id="validation-daily-date"
                type="date"
                min={periodBounds?.min}
                max={periodBounds?.max}
                value={dailyDate}
                onChange={(event) => onDailyDateChange(event.target.value)}
                disabled={!isDraft || validating}
                className="h-10 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800 outline-none transition focus:border-blue-600 focus:ring-2 focus:ring-blue-100 disabled:cursor-not-allowed disabled:bg-slate-100"
              />
              {periodBounds && (
                <p className="text-[11px] text-slate-500">
                  Valid range: {periodBounds.min} to {periodBounds.max}
                </p>
              )}
            </div>
          </div>

          <button
            type="button"
            onClick={onRequestDailyValidation}
            disabled={!isDraft || validating}
            className="mt-4 inline-flex h-10 cursor-pointer items-center justify-center gap-2 rounded-xl border border-sky-300 bg-white px-4 text-sm font-semibold text-sky-800 transition hover:bg-sky-50 disabled:cursor-not-allowed disabled:border-slate-200 disabled:bg-slate-100 disabled:text-slate-400"
          >
            <Play className="h-4 w-4" />
            <span>Validate Daily</span>
          </button>
        </div>

        {/* Monthly Validation Card */}
        <div className="flex flex-col justify-between rounded-xl border border-indigo-200/80 bg-gradient-to-br from-white to-indigo-50/40 p-4">
          <div>
            <div className="flex items-center gap-2">
              <CalendarRange className="h-4 w-4 text-indigo-600" />
              <h4 className="text-sm font-bold text-slate-900">
                Monthly Validation
              </h4>
            </div>
            <p className="mt-1 text-xs text-slate-600">
              Evaluates every day of {periodLabel} for Roster #{roster.roster_id}{' '}
              and persists one MONTHLY validation run with daily summaries.
            </p>

            <div className="mt-3 rounded-lg border border-slate-200 bg-white px-3.5 py-2.5 text-xs text-slate-600">
              <div>
                <span className="font-semibold text-slate-800">Scope:</span>{' '}
                Full Month ({periodLabel})
              </div>
              <div className="mt-1">
                <span className="font-semibold text-slate-800">
                  Target Roster:
                </span>{' '}
                Roster #{roster.roster_id} ({roster.roster_status} v
                {roster.version})
              </div>
            </div>
          </div>

          <button
            type="button"
            onClick={onRequestMonthlyValidation}
            disabled={!isDraft || validating}
            className="mt-4 inline-flex h-10 cursor-pointer items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-blue-600 to-indigo-600 px-4 text-sm font-semibold text-white shadow-xs transition hover:from-blue-700 hover:to-indigo-700 disabled:cursor-not-allowed disabled:bg-slate-300 disabled:text-slate-500"
          >
            <Play className="h-4 w-4" />
            <span>Validate Monthly</span>
          </button>
        </div>
      </div>
    </section>
  );
}

export default ValidationTriggerPanel;
