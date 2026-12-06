import { useEffect, useRef, useState } from 'react';
import { AlertCircle, Loader2, PlusCircle, X } from 'lucide-react';
import {
  createDraftRoster,
  parseRosterApiError,
} from '../../services/rosterService';

const MONTH_OPTIONS = [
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

const CREATE_ROSTER_FALLBACKS = {
  400: 'Month (1-12) and Year (2000-2100) must be valid.',
  409: 'A Draft roster already exists for this month and year.',
  422: 'Submitted roster fields failed request validation.',
  500: 'Server error while creating Draft roster.',
};

function CreateDraftRosterModal({
  defaultMonth = 1,
  defaultYear = '2027',
  onClose,
  onSuccess,
}) {
  const [month, setMonth] = useState(
    defaultMonth >= 1 && defaultMonth <= 12 ? Number(defaultMonth) : 1
  );
  const [year, setYear] = useState(String(defaultYear || '2027'));
  const [createdBy, setCreatedBy] = useState('');
  const [formError, setFormError] = useState(null);
  const [submitError, setSubmitError] = useState(null);
  const [submitting, setSubmitting] = useState(false);

  const isSubmittingRef = useRef(false);
  const controllerRef = useRef(null);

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

  const handleSubmit = async (event) => {
    event.preventDefault();
    if (isSubmittingRef.current || submitting) {
      return;
    }

    const numericMonth = Number(month);
    if (!Number.isInteger(numericMonth) || numericMonth < 1 || numericMonth > 12) {
      setFormError('Month must be between 1 and 12.');
      setSubmitError(null);
      return;
    }

    const trimmedYear = String(year).trim();
    if (!/^\d{4}$/.test(trimmedYear)) {
      setFormError('Year must be a valid 4-digit year between 2000 and 2100.');
      setSubmitError(null);
      return;
    }
    const numericYear = Number(trimmedYear);
    if (numericYear < 2000 || numericYear > 2100) {
      setFormError('Year must be between 2000 and 2100.');
      setSubmitError(null);
      return;
    }

    const trimmedCreatedBy = createdBy.trim();
    if (trimmedCreatedBy.length > 100) {
      setFormError('Created By cannot exceed 100 characters.');
      setSubmitError(null);
      return;
    }

    setFormError(null);
    setSubmitError(null);
    isSubmittingRef.current = true;
    setSubmitting(true);

    const controller = new AbortController();
    controllerRef.current = controller;

    try {
      const created = await createDraftRoster(
        {
          month: numericMonth,
          year: numericYear,
          created_by: trimmedCreatedBy || null,
        },
        { signal: controller.signal }
      );
      if (controller.signal.aborted) {
        return;
      }
      isSubmittingRef.current = false;
      setSubmitting(false);
      onSuccess(created);
    } catch (error) {
      isSubmittingRef.current = false;
      setSubmitting(false);
      if (controller.signal.aborted) {
        return;
      }
      const parsed = parseRosterApiError(error, {
        fallbackMessages: CREATE_ROSTER_FALLBACKS,
      });
      if (parsed.isCanceled) {
        return;
      }
      setSubmitError(parsed.message);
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
        aria-labelledby="create-draft-roster-title"
        className="w-full max-w-md overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xl"
      >
        <div className="flex items-start justify-between gap-3 border-b border-slate-200 px-6 py-4">
          <div className="flex items-center gap-2">
            <PlusCircle className="h-5 w-5 text-blue-600" />
            <div>
              <h2
                id="create-draft-roster-title"
                className="text-lg font-semibold text-slate-900"
              >
                Create Draft Roster
              </h2>
              <p className="text-xs text-slate-500">
                Creates a new Draft roster version for a planning month.
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            disabled={submitting}
            aria-label="Close Create Draft Roster dialog"
            className="inline-flex h-8 w-8 cursor-pointer items-center justify-center rounded-lg border border-slate-200 bg-white text-slate-500 transition hover:bg-slate-50 hover:text-slate-700 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} noValidate>
          <div className="space-y-4 px-6 py-5">
            {(formError || submitError) && (
              <div
                role="alert"
                className="flex items-start gap-2.5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800"
              >
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
                <span>{formError || submitError}</span>
              </div>
            )}

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div className="flex flex-col gap-1.5">
                <label
                  htmlFor="create-roster-month"
                  className="text-xs font-semibold uppercase tracking-wide text-slate-600"
                >
                  Month <span className="text-rose-600">*</span>
                </label>
                <select
                  id="create-roster-month"
                  value={month}
                  onChange={(event) => {
                    setMonth(Number(event.target.value));
                    setFormError(null);
                    setSubmitError(null);
                  }}
                  disabled={submitting}
                  className="h-10 rounded-lg border border-slate-200 bg-white px-3 text-sm font-medium text-slate-800 outline-none transition focus:border-blue-600 focus:ring-2 focus:ring-blue-100 disabled:cursor-not-allowed disabled:bg-slate-50"
                >
                  {MONTH_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              </div>

              <div className="flex flex-col gap-1.5">
                <label
                  htmlFor="create-roster-year"
                  className="text-xs font-semibold uppercase tracking-wide text-slate-600"
                >
                  Year <span className="text-rose-600">*</span>
                </label>
                <input
                  id="create-roster-year"
                  type="number"
                  min={2000}
                  max={2100}
                  step={1}
                  value={year}
                  onChange={(event) => {
                    setYear(event.target.value);
                    setFormError(null);
                    setSubmitError(null);
                  }}
                  disabled={submitting}
                  className="h-10 rounded-lg border border-slate-200 bg-white px-3 text-sm font-medium text-slate-800 tabular-nums outline-none transition focus:border-blue-600 focus:ring-2 focus:ring-blue-100 disabled:cursor-not-allowed disabled:bg-slate-50"
                />
              </div>
            </div>

            <div className="flex flex-col gap-1.5">
              <label
                htmlFor="create-roster-created-by"
                className="text-xs font-semibold uppercase tracking-wide text-slate-600"
              >
                Created By <span className="text-slate-400">(Optional)</span>
              </label>
              <input
                id="create-roster-created-by"
                type="text"
                maxLength={100}
                placeholder="e.g. Operations Manager"
                value={createdBy}
                onChange={(event) => {
                  setCreatedBy(event.target.value);
                  setFormError(null);
                  setSubmitError(null);
                }}
                disabled={submitting}
                className="h-10 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800 outline-none transition focus:border-blue-600 focus:ring-2 focus:ring-blue-100 disabled:cursor-not-allowed disabled:bg-slate-50"
              />
            </div>

            <p className="text-xs text-slate-500">
              Only one Draft roster can exist per month and year at a time. If
              earlier non-Draft versions exist, the new Draft receives the next
              sequential version number.
            </p>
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
              type="submit"
              disabled={submitting}
              className="inline-flex h-10 cursor-pointer items-center gap-2 rounded-xl bg-gradient-to-r from-blue-600 to-indigo-600 px-4 text-sm font-semibold text-white shadow-xs transition hover:from-blue-700 hover:to-indigo-700 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {submitting ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <PlusCircle className="h-4 w-4" />
              )}
              <span>{submitting ? 'Creating...' : 'Create Draft Roster'}</span>
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

export default CreateDraftRosterModal;
