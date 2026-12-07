import {
  AlertCircle,
  ArrowRight,
  CalendarX2,
  Loader2,
} from 'lucide-react';
import { Link } from 'react-router-dom';

function DashboardStateBanner({ loading, emptyNoRosters, errorInfo, onRetry }) {
  if (loading) {
    return (
      <section
        aria-live="polite"
        className="flex flex-col items-center justify-center gap-3 rounded-2xl border border-slate-200/90 bg-white px-6 py-12 text-center shadow-xs"
      >
        <Loader2
          className="h-8 w-8 animate-spin text-blue-600"
          aria-hidden="true"
        />
        <div className="space-y-1">
          <p className="text-sm font-semibold text-slate-900">
            Loading roster dashboard summary...
          </p>
          <p className="text-xs text-slate-600">
            Calculating operational days, required staffing, and saved Working
            assignments.
          </p>
        </div>
      </section>
    );
  }

  if (emptyNoRosters) {
    return (
      <section
        role="status"
        className="rounded-2xl border border-slate-200/90 bg-white p-6 shadow-xs"
      >
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-start gap-3.5">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border border-blue-200 bg-blue-50 text-blue-600">
              <CalendarX2 className="h-5 w-5" aria-hidden="true" />
            </div>
            <div className="space-y-1.5">
              <h3 className="text-base font-semibold text-slate-900">
                No Rosters Available Yet
              </h3>
              <p className="text-sm leading-relaxed text-slate-600">
                Create a Draft roster in Roster Management to inspect staffing
                KPIs, daily staffing demand, and process-level breakdowns here.
              </p>
            </div>
          </div>

          <Link
            to="/roster-management"
            className="inline-flex h-10 shrink-0 items-center gap-2 rounded-xl bg-gradient-to-r from-blue-600 to-indigo-600 px-4 text-xs font-semibold text-white shadow-xs transition-colors hover:from-blue-700 hover:to-indigo-700 sm:text-sm"
          >
            <span>Go to Roster Management</span>
            <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
          </Link>
        </div>
      </section>
    );
  }

  if (!errorInfo) {
    return null;
  }

  return (
    <section
      role="alert"
      className="rounded-2xl border border-rose-200 bg-white p-6 shadow-xs"
    >
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-start gap-3.5">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border border-rose-200 bg-rose-50 text-rose-700">
            <AlertCircle className="h-5 w-5" aria-hidden="true" />
          </div>
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-base font-semibold text-slate-900">
                {errorInfo.status === 404
                  ? 'Roster Not Found'
                  : 'Unable to Load Dashboard Data'}
              </h3>
              {errorInfo.status && (
                <span className="inline-flex rounded-full border border-rose-200 bg-rose-50 px-2 py-0.5 text-xs font-medium text-rose-800">
                  HTTP {errorInfo.status}
                </span>
              )}
            </div>
            <p className="text-sm text-slate-600">{errorInfo.message}</p>
          </div>
        </div>

        <button
          type="button"
          onClick={onRetry}
          className="inline-flex h-10 shrink-0 cursor-pointer items-center rounded-xl bg-gradient-to-r from-blue-600 to-indigo-600 px-4 text-xs font-semibold text-white transition-colors hover:from-blue-700 hover:to-indigo-700 sm:text-sm"
        >
          Retry
        </button>
      </div>
    </section>
  );
}

export default DashboardStateBanner;
