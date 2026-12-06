import { useEffect, useRef, useState } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  Loader2,
  Lock,
  ShieldCheck,
  X,
} from 'lucide-react';
import {
  finaliseRoster,
  parseRosterApiError,
  publishRoster,
} from '../../services/rosterService';
import { formatRosterMonthName } from '../../utils/rosterUtils';

const LIFECYCLE_FALLBACKS = {
  400: 'Invalid roster status transition request.',
  404: 'Target roster was not found.',
  409: 'Roster cannot transition from its current status.',
  500: 'Server error while updating roster status.',
};

function RosterStatusTransitionDialog({ roster, targetStatus, onClose, onSuccess }) {
  const [errorMsg, setErrorMsg] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  const isSubmittingRef = useRef(false);
  const controllerRef = useRef(null);

  const isPublish = targetStatus === 'Published';
  const periodLabel = `${formatRosterMonthName(roster.month)} ${roster.year}`;

  useEffect(() => {
    const handleKeyDown = (event) => {
      if (event.key === 'Escape' && !isSubmittingRef.current) {
        onClose();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [onClose]);

  useEffect(() => {
    return () => {
      if (controllerRef.current) {
        controllerRef.current.abort();
      }
    };
  }, []);

  const handleConfirm = async () => {
    if (isSubmittingRef.current || submitting) {
      return;
    }

    setErrorMsg(null);
    isSubmittingRef.current = true;
    setSubmitting(true);

    const controller = new AbortController();
    controllerRef.current = controller;

    try {
      const updated = isPublish
        ? await publishRoster(roster.roster_id, { signal: controller.signal })
        : await finaliseRoster(roster.roster_id, { signal: controller.signal });

      if (controller.signal.aborted) {
        return;
      }
      isSubmittingRef.current = false;
      setSubmitting(false);
      onSuccess(updated);
    } catch (error) {
      isSubmittingRef.current = false;
      setSubmitting(false);
      if (controller.signal.aborted) {
        return;
      }
      const parsed = parseRosterApiError(error, {
        fallbackMessages: LIFECYCLE_FALLBACKS,
      });
      if (parsed.isCanceled) {
        return;
      }
      setErrorMsg(parsed.message);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/45 p-4 backdrop-blur-[1px]"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget && !submitting) {
          onClose();
        }
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="roster-transition-title"
        className="w-full max-w-md overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xl"
      >
        <div className="flex items-start justify-between gap-3 border-b border-slate-200 px-6 py-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full border border-blue-200 bg-blue-50 text-blue-600">
              {isPublish ? (
                <ShieldCheck className="h-5 w-5" />
              ) : (
                <Lock className="h-5 w-5" />
              )}
            </div>
            <div>
              <h2
                id="roster-transition-title"
                className="text-base font-semibold text-slate-900"
              >
                {isPublish ? 'Publish Draft Roster' : 'Finalise Published Roster'}
              </h2>
              <p className="text-xs text-slate-500">
                Roster #{roster.roster_id} • {periodLabel} (v{roster.version})
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            disabled={submitting}
            aria-label="Close roster status dialog"
            className="inline-flex h-8 w-8 cursor-pointer items-center justify-center rounded-lg border border-slate-200 bg-white text-slate-500 transition hover:bg-slate-50 hover:text-slate-700 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="space-y-4 px-6 py-5 text-sm text-slate-700">
          {errorMsg && (
            <div
              role="alert"
              className="flex items-start gap-2.5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800"
            >
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
              <span>{errorMsg}</span>
            </div>
          )}

          <p>
            {isPublish
              ? 'Publishing transitions this roster from Draft to Published. Published rosters lock entries against editing, adding, deleting, or running Draft validation, while preserving all saved entries and validation history.'
              : 'Finalising transitions this roster from Published to Finalised. Finalised rosters remain read-only for historical reference with validation and audit records preserved.'}
          </p>

          <div className="rounded-xl border border-slate-200 bg-slate-50 px-4 py-3 text-xs">
            <div className="flex justify-between py-1">
              <span className="font-semibold text-slate-500">Current Status</span>
              <span className="font-semibold text-slate-800">
                {roster.roster_status}
              </span>
            </div>
            <div className="flex justify-between py-1">
              <span className="font-semibold text-slate-500">Target Status</span>
              <span className="font-semibold text-blue-700">
                {targetStatus}
              </span>
            </div>
          </div>
        </div>

        <div className="flex items-center justify-end gap-2.5 border-t border-slate-200 bg-slate-50 px-6 py-4">
          <button
            type="button"
            onClick={onClose}
            disabled={submitting}
            className="inline-flex h-10 cursor-pointer items-center rounded-lg border border-slate-200 bg-white px-4 text-sm font-medium text-slate-700 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
          >
            Cancel
          </button>

          <button
            type="button"
            onClick={handleConfirm}
            disabled={submitting}
            className="inline-flex h-10 cursor-pointer items-center gap-2 rounded-xl bg-gradient-to-r from-blue-600 to-indigo-600 px-4 text-sm font-semibold text-white shadow-xs transition hover:from-blue-700 hover:to-indigo-700 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {submitting ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <CheckCircle2 className="h-4 w-4" />
            )}
            <span>
              {submitting
                ? 'Updating Status...'
                : isPublish
                  ? 'Confirm Publish'
                  : 'Confirm Finalise'}
            </span>
          </button>
        </div>
      </div>
    </div>
  );
}

export default RosterStatusTransitionDialog;
