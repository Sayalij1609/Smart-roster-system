import { useEffect } from 'react';
import { Loader2, ShieldCheck, X } from 'lucide-react';
import { formatRosterMonthName } from '../../utils/rosterUtils';

function ValidationConfirmDialog({
  pendingAction,
  roster,
  validating,
  onCancel,
  onConfirm,
}) {
  const isDaily = pendingAction?.scope === 'DAILY';
  const periodLabel = `${formatRosterMonthName(roster.month)} ${roster.year}`;

  useEffect(() => {
    const handleKeyDown = (event) => {
      if (event.key === 'Escape' && !validating) {
        onCancel();
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => {
      window.removeEventListener('keydown', handleKeyDown);
    };
  }, [onCancel, validating]);

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/45 p-4 backdrop-blur-[1px]"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget && !validating) {
          onCancel();
        }
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="confirm-validation-title"
        className="w-full max-w-md overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xl"
      >
        <div className="flex items-start justify-between gap-3 border-b border-slate-200 px-6 py-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full border border-blue-200 bg-blue-50 text-blue-600">
              <ShieldCheck className="h-5 w-5" />
            </div>
            <div>
              <h2
                id="confirm-validation-title"
                className="text-base font-semibold text-slate-900"
              >
                Confirm {isDaily ? 'Daily' : 'Monthly'} Validation
              </h2>
              <p className="text-xs text-slate-500">
                Roster #{roster.roster_id} • {periodLabel}
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={onCancel}
            disabled={validating}
            aria-label="Cancel validation confirmation"
            className="inline-flex h-8 w-8 cursor-pointer items-center justify-center rounded-lg border border-slate-200 bg-white text-slate-500 transition hover:bg-slate-50 hover:text-slate-700 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="space-y-3 px-6 py-5 text-sm text-slate-700">
          <p>
            Running validation records a persisted validation run and any
            detected conflicts in the database. Saved roster entries themselves{' '}
            <strong className="font-semibold text-slate-900">
              will not be modified
            </strong>
            .
          </p>

          <div className="rounded-xl border border-slate-200 bg-slate-50 p-3.5 text-xs">
            <div className="flex justify-between gap-2 py-1">
              <span className="font-semibold text-slate-500">Scope</span>
              <span className="font-semibold text-slate-900">
                {isDaily ? 'DAILY' : 'MONTHLY'}
              </span>
            </div>
            <div className="flex justify-between gap-2 py-1">
              <span className="font-semibold text-slate-500">
                {isDaily ? 'Target Date' : 'Target Period'}
              </span>
              <span className="font-medium text-slate-900 tabular-nums">
                {isDaily ? pendingAction.roster_date : periodLabel}
              </span>
            </div>
            <div className="flex justify-between gap-2 py-1">
              <span className="font-semibold text-slate-500">Validated By</span>
              <span className="font-medium text-slate-900">
                {pendingAction.validated_by || 'Not specified'}
              </span>
            </div>
          </div>
        </div>

        <div className="flex items-center justify-end gap-2.5 border-t border-slate-200 bg-slate-50 px-6 py-4">
          <button
            type="button"
            onClick={onCancel}
            disabled={validating}
            className="inline-flex h-10 cursor-pointer items-center rounded-lg border border-slate-200 bg-white px-4 text-sm font-medium text-slate-700 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
          >
            Cancel
          </button>

          <button
            type="button"
            onClick={onConfirm}
            disabled={validating}
            className="inline-flex h-10 cursor-pointer items-center gap-2 rounded-xl bg-gradient-to-r from-blue-600 to-indigo-600 px-4 text-sm font-semibold text-white shadow-xs transition hover:from-blue-700 hover:to-indigo-700 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {validating && <Loader2 className="h-4 w-4 animate-spin" />}
            <span>
              {validating ? 'Running Validation...' : 'Confirm & Validate'}
            </span>
          </button>
        </div>
      </div>
    </div>
  );
}

export default ValidationConfirmDialog;
