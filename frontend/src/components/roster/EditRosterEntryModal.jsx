import { useEffect, useRef, useState } from 'react';
import {
  AlertCircle,
  Calendar,
  Loader2,
  Pencil,
  Save,
  X,
} from 'lucide-react';
import {
  parseRosterApiError,
  updateRosterEntry,
} from '../../services/rosterService';
import {
  ALLOWED_SCHEDULE_STATUSES,
  formatRosterMonthName,
  getMonthDateBounds,
  normalizeTimeForInput,
  parsePositiveInt,
  SCHEDULE_STATUS_OPTIONS,
  validateDateInRosterPeriod,
  validateShiftWindow,
} from '../../utils/rosterUtils';

const ENTRY_PATCH_FALLBACKS = {
  400: 'Update failed roster or validation checks.',
  404: 'Target roster entry or referenced record was not found.',
  409: 'Update conflicts with an existing entry for this assignment and date.',
  422: 'Submitted update fields failed request validation.',
  500: 'Server error while updating the roster entry.',
};

function EditRosterEntryModal({ roster, entry, onClose, onSuccess }) {
  const periodBounds = getMonthDateBounds(roster.year, roster.month);
  const periodLabel = `${formatRosterMonthName(roster.month)} ${roster.year}`;

  const origEmployeeId = String(entry.employee?.employee_id ?? '');
  const origAssignmentId = String(entry.assignment?.assignment_id ?? '');
  const origRosterDate = String(entry.roster_date ?? '');
  const origScheduleStatus = String(entry.schedule_status ?? '');
  const origShiftStart = normalizeTimeForInput(entry.shift_start);
  const origShiftEnd = normalizeTimeForInput(entry.shift_end);

  const [employeeId, setEmployeeId] = useState(origEmployeeId);
  const [assignmentId, setAssignmentId] = useState(origAssignmentId);
  const [rosterDate, setRosterDate] = useState(origRosterDate);
  const [scheduleStatus, setScheduleStatus] = useState(origScheduleStatus);
  const [shiftStart, setShiftStart] = useState(origShiftStart);
  const [shiftEnd, setShiftEnd] = useState(origShiftEnd);
  const [changedBy, setChangedBy] = useState('');

  const [formError, setFormError] = useState(null);
  const [submitError, setSubmitError] = useState(null);
  const [submitting, setSubmitting] = useState(false);

  const isSubmittingRef = useRef(false);
  const submitControllerRef = useRef(null);

  useEffect(() => {
    const handleKeyDown = (event) => {
      if (event.key === 'Escape' && !isSubmittingRef.current) {
        onClose();
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => {
      window.removeEventListener('keydown', handleKeyDown);
    };
  }, [onClose]);

  useEffect(() => {
    return () => {
      if (submitControllerRef.current) {
        submitControllerRef.current.abort();
      }
    };
  }, []);

  const modifiedLabels = [];
  if (String(employeeId).trim() !== origEmployeeId) {
    modifiedLabels.push('Employee ID');
  }
  if (String(assignmentId).trim() !== origAssignmentId) {
    modifiedLabels.push('Assignment ID');
  }
  if (String(rosterDate).trim() !== origRosterDate) {
    modifiedLabels.push('Roster Date');
  }
  if (scheduleStatus !== origScheduleStatus) {
    modifiedLabels.push('Schedule Status');
  }
  if (shiftStart !== origShiftStart) {
    modifiedLabels.push(shiftStart ? 'Shift Start' : 'Shift Start (Clear)');
  }
  if (shiftEnd !== origShiftEnd) {
    modifiedLabels.push(shiftEnd ? 'Shift End' : 'Shift End (Clear)');
  }

  const buildValidatedPatchPayload = () => {
    const employeeCheck = parsePositiveInt(employeeId, 'Employee ID', {
      required: true,
    });
    if (employeeCheck.error || !employeeCheck.value) {
      return { payload: null, error: employeeCheck.error };
    }

    const assignmentCheck = parsePositiveInt(assignmentId, 'Assignment ID', {
      required: true,
    });
    if (assignmentCheck.error || !assignmentCheck.value) {
      return { payload: null, error: assignmentCheck.error };
    }

    const dateCheck = validateDateInRosterPeriod(
      rosterDate,
      roster.month,
      roster.year
    );
    if (dateCheck.error || !dateCheck.value) {
      return { payload: null, error: dateCheck.error };
    }

    if (!ALLOWED_SCHEDULE_STATUSES.has(scheduleStatus)) {
      return { payload: null, error: 'Select a valid Schedule Status.' };
    }

    const shiftWindow = validateShiftWindow(shiftStart, shiftEnd);
    if (!shiftWindow.valid) {
      return { payload: null, error: shiftWindow.error };
    }

    const trimmedChangedBy = changedBy.trim();
    if (trimmedChangedBy.length > 100) {
      return {
        payload: null,
        error: 'Changed By cannot exceed 100 characters.',
      };
    }

    const patchPayload = {};

    if (employeeCheck.value !== Number(origEmployeeId)) {
      patchPayload.employee_id = employeeCheck.value;
    }
    if (assignmentCheck.value !== Number(origAssignmentId)) {
      patchPayload.assignment_id = assignmentCheck.value;
    }
    if (dateCheck.value !== origRosterDate) {
      patchPayload.roster_date = dateCheck.value;
    }
    if (scheduleStatus !== origScheduleStatus) {
      patchPayload.schedule_status = scheduleStatus;
    }
    if (shiftStart !== origShiftStart) {
      patchPayload.shift_start = shiftStart ? shiftStart : null;
    }
    if (shiftEnd !== origShiftEnd) {
      patchPayload.shift_end = shiftEnd ? shiftEnd : null;
    }

    if (Object.keys(patchPayload).length === 0) {
      return {
        payload: null,
        error: trimmedChangedBy
          ? 'Please change at least one roster entry field in addition to Changed By.'
          : 'No changes detected. Modify at least one entry field before saving.',
      };
    }

    if (trimmedChangedBy) {
      patchPayload.changed_by = trimmedChangedBy;
    }

    return { payload: patchPayload, error: null };
  };

  const handleSubmit = async (event) => {
    event.preventDefault();

    if (isSubmittingRef.current || submitting) {
      return;
    }

    const validation = buildValidatedPatchPayload();
    if (validation.error || !validation.payload) {
      setFormError(validation.error);
      setSubmitError(null);
      return;
    }

    setFormError(null);
    setSubmitError(null);
    isSubmittingRef.current = true;
    setSubmitting(true);

    const controller = new AbortController();
    submitControllerRef.current = controller;

    try {
      const updatedEntry = await updateRosterEntry(
        entry.entry_id,
        validation.payload,
        { signal: controller.signal }
      );
      if (controller.signal.aborted) {
        return;
      }
      isSubmittingRef.current = false;
      setSubmitting(false);
      onSuccess(updatedEntry);
    } catch (error) {
      isSubmittingRef.current = false;
      setSubmitting(false);
      if (controller.signal.aborted) {
        return;
      }
      const parsed = parseRosterApiError(error, {
        fallbackMessages: ENTRY_PATCH_FALLBACKS,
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
        aria-labelledby="edit-roster-entry-title"
        className="flex max-h-[92vh] w-full max-w-2xl flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xl"
      >
        <div className="flex items-start justify-between gap-4 border-b border-slate-200 px-6 py-4">
          <div>
            <div className="flex items-center gap-2">
              <Pencil className="h-5 w-5 text-blue-600" />
              <h2
                id="edit-roster-entry-title"
                className="text-lg font-bold text-slate-900"
              >
                Edit Roster Entry
              </h2>
            </div>

            <div className="mt-2 flex flex-wrap items-center gap-2 text-xs">
              <span className="inline-flex items-center rounded-full border border-blue-200 bg-blue-50 px-2.5 py-0.5 font-semibold text-blue-700 tabular-nums">
                Entry #{entry.entry_id}
              </span>
              <span className="inline-flex items-center rounded-full border border-slate-200 bg-slate-50 px-2.5 py-0.5 font-semibold text-slate-700 tabular-nums">
                Roster #{roster.roster_id}
              </span>
              <span className="inline-flex items-center rounded-full border border-slate-200 bg-white px-2.5 py-0.5 font-medium text-slate-700">
                {periodLabel}
              </span>
              <span className="inline-flex items-center rounded-full border border-slate-200 bg-white px-2.5 py-0.5 font-medium text-slate-700 tabular-nums">
                Version v{roster.version}
              </span>
              <span className="inline-flex items-center rounded-full border border-slate-200 bg-white px-2.5 py-0.5 font-medium text-slate-700">
                {roster.roster_status}
              </span>
            </div>

            {(entry.employee?.full_name ||
              entry.process?.process_name ||
              entry.brand?.brand_name) && (
              <p className="mt-2 text-xs text-slate-500">
                Current row:{' '}
                <span className="font-medium text-slate-700">
                  {entry.employee?.full_name || `Employee #${origEmployeeId}`}
                </span>
                {entry.process?.process_name && (
                  <>
                    {' '}
                    • <span>{entry.process.process_name}</span>
                  </>
                )}
                {entry.brand?.brand_name && (
                  <>
                    {' '}
                    • <span>{entry.brand.brand_name}</span>
                  </>
                )}
              </p>
            )}
          </div>

          <button
            type="button"
            onClick={onClose}
            disabled={submitting}
            aria-label="Close Edit Roster Entry dialog"
            className="inline-flex h-8 w-8 cursor-pointer items-center justify-center rounded-lg border border-slate-200 bg-white text-slate-500 transition hover:bg-slate-50 hover:text-slate-700 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form
          onSubmit={handleSubmit}
          className="flex flex-1 flex-col overflow-hidden"
          noValidate
        >
          <div className="flex-1 space-y-5 overflow-y-auto px-6 py-5">
            {(formError || submitError) && (
              <div
                role="alert"
                className="flex items-start gap-2.5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800"
              >
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
                <span>{formError || submitError}</span>
              </div>
            )}

            <div className="rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-xs text-slate-600">
              {modifiedLabels.length > 0 ? (
                <span>
                  <strong className="font-semibold text-blue-700">
                    Fields to update:
                  </strong>{' '}
                  {modifiedLabels.join(', ')}
                </span>
              ) : (
                <span>
                  Only changed fields are sent in PATCH requests. Modify any
                  field below to save updates.
                </span>
              )}
            </div>

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div className="flex flex-col gap-1.5">
                <label
                  htmlFor="edit-entry-employee-id"
                  className="text-xs font-semibold uppercase tracking-wide text-slate-600"
                >
                  Employee ID <span className="text-rose-600">*</span>
                </label>
                <input
                  id="edit-entry-employee-id"
                  type="number"
                  min={1}
                  step={1}
                  value={employeeId}
                  onChange={(event) => {
                    setEmployeeId(event.target.value);
                    setFormError(null);
                    setSubmitError(null);
                  }}
                  disabled={submitting}
                  required
                  className="h-10 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800 tabular-nums outline-none transition focus:border-blue-600 focus:ring-2 focus:ring-blue-100 disabled:cursor-not-allowed disabled:bg-slate-50"
                />
              </div>

              <div className="flex flex-col gap-1.5">
                <label
                  htmlFor="edit-entry-assignment-id"
                  className="text-xs font-semibold uppercase tracking-wide text-slate-600"
                >
                  Assignment ID <span className="text-rose-600">*</span>
                </label>
                <input
                  id="edit-entry-assignment-id"
                  type="number"
                  min={1}
                  step={1}
                  value={assignmentId}
                  onChange={(event) => {
                    setAssignmentId(event.target.value);
                    setFormError(null);
                    setSubmitError(null);
                  }}
                  disabled={submitting}
                  required
                  className="h-10 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800 tabular-nums outline-none transition focus:border-blue-600 focus:ring-2 focus:ring-blue-100 disabled:cursor-not-allowed disabled:bg-slate-50"
                />
              </div>

              <div className="flex flex-col gap-1.5">
                <label
                  htmlFor="edit-entry-roster-date"
                  className="text-xs font-semibold uppercase tracking-wide text-slate-600"
                >
                  Roster Date <span className="text-rose-600">*</span>
                </label>
                <div className="relative">
                  <Calendar className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                  <input
                    id="edit-entry-roster-date"
                    type="date"
                    min={periodBounds?.min}
                    max={periodBounds?.max}
                    value={rosterDate}
                    onChange={(event) => {
                      setRosterDate(event.target.value);
                      setFormError(null);
                      setSubmitError(null);
                    }}
                    disabled={submitting}
                    required
                    className="h-10 w-full rounded-lg border border-slate-200 bg-white pl-9 pr-3 text-sm text-slate-800 outline-none transition focus:border-blue-600 focus:ring-2 focus:ring-blue-100 disabled:cursor-not-allowed disabled:bg-slate-50"
                  />
                </div>
                {periodBounds && (
                  <p className="text-xs text-slate-500">
                    Must stay within {periodBounds.min} to {periodBounds.max}
                  </p>
                )}
              </div>

              <div className="flex flex-col gap-1.5">
                <label
                  htmlFor="edit-entry-status"
                  className="text-xs font-semibold uppercase tracking-wide text-slate-600"
                >
                  Schedule Status <span className="text-rose-600">*</span>
                </label>
                <select
                  id="edit-entry-status"
                  value={scheduleStatus}
                  onChange={(event) => {
                    setScheduleStatus(event.target.value);
                    setFormError(null);
                    setSubmitError(null);
                  }}
                  disabled={submitting}
                  className="h-10 rounded-lg border border-slate-200 bg-white px-3 text-sm font-medium text-slate-800 outline-none transition focus:border-blue-600 focus:ring-2 focus:ring-blue-100 disabled:cursor-not-allowed disabled:bg-slate-50"
                >
                  {SCHEDULE_STATUS_OPTIONS.map((statusOption) => (
                    <option key={statusOption} value={statusOption}>
                      {statusOption}
                    </option>
                  ))}
                </select>
              </div>

              <div className="flex flex-col gap-1.5">
                <div className="flex items-center justify-between">
                  <label
                    htmlFor="edit-entry-shift-start"
                    className="text-xs font-semibold uppercase tracking-wide text-slate-600"
                  >
                    Shift Start
                  </label>
                  {shiftStart && (
                    <button
                      type="button"
                      onClick={() => {
                        setShiftStart('');
                        setFormError(null);
                        setSubmitError(null);
                      }}
                      disabled={submitting}
                      className="cursor-pointer text-xs font-medium text-blue-600 hover:underline disabled:cursor-not-allowed disabled:opacity-50"
                    >
                      Clear
                    </button>
                  )}
                </div>
                <input
                  id="edit-entry-shift-start"
                  type="time"
                  value={shiftStart}
                  onChange={(event) => {
                    setShiftStart(event.target.value);
                    setFormError(null);
                    setSubmitError(null);
                  }}
                  disabled={submitting}
                  className="h-10 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800 tabular-nums outline-none transition focus:border-blue-600 focus:ring-2 focus:ring-blue-100 disabled:cursor-not-allowed disabled:bg-slate-50"
                />
              </div>

              <div className="flex flex-col gap-1.5">
                <div className="flex items-center justify-between">
                  <label
                    htmlFor="edit-entry-shift-end"
                    className="text-xs font-semibold uppercase tracking-wide text-slate-600"
                  >
                    Shift End
                  </label>
                  {shiftEnd && (
                    <button
                      type="button"
                      onClick={() => {
                        setShiftEnd('');
                        setFormError(null);
                        setSubmitError(null);
                      }}
                      disabled={submitting}
                      className="cursor-pointer text-xs font-medium text-blue-600 hover:underline disabled:cursor-not-allowed disabled:opacity-50"
                    >
                      Clear
                    </button>
                  )}
                </div>
                <input
                  id="edit-entry-shift-end"
                  type="time"
                  value={shiftEnd}
                  onChange={(event) => {
                    setShiftEnd(event.target.value);
                    setFormError(null);
                    setSubmitError(null);
                  }}
                  disabled={submitting}
                  className="h-10 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800 tabular-nums outline-none transition focus:border-blue-600 focus:ring-2 focus:ring-blue-100 disabled:cursor-not-allowed disabled:bg-slate-50"
                />
              </div>
            </div>

            <div className="flex flex-col gap-1.5">
              <label
                htmlFor="edit-entry-changed-by"
                className="text-xs font-semibold uppercase tracking-wide text-slate-600"
              >
                Changed By <span className="text-slate-400">(Optional)</span>
              </label>
              <input
                id="edit-entry-changed-by"
                type="text"
                maxLength={100}
                placeholder="e.g. ops_manager"
                value={changedBy}
                onChange={(event) => {
                  setChangedBy(event.target.value);
                  setFormError(null);
                  setSubmitError(null);
                }}
                disabled={submitting}
                className="h-10 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800 outline-none transition focus:border-blue-600 focus:ring-2 focus:ring-blue-100 disabled:cursor-not-allowed disabled:bg-slate-50"
              />
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-end gap-2.5 border-t border-slate-200 bg-slate-50 px-6 py-4">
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
                <Save className="h-4 w-4" />
              )}
              <span>{submitting ? 'Saving Changes...' : 'Save Changes'}</span>
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

export default EditRosterEntryModal;
