import { useEffect, useRef, useState } from 'react';
import {
  AlertCircle,
  Calendar,
  Check,
  ChevronDown,
  ChevronUp,
  Info,
  Loader2,
  PlusCircle,
  Search,
  UserCheck,
  X,
} from 'lucide-react';
import {
  createRosterEntry,
  getBackupRecommendations,
  getEligibleEmployees,
  parseRosterApiError,
} from '../../services/rosterService';
import {
  ALLOWED_SCHEDULE_STATUSES,
  formatRosterMonthName,
  getMonthDateBounds,
  parsePositiveInt,
  SCHEDULE_STATUS_OPTIONS,
  validateDateInRosterPeriod,
} from '../../utils/rosterUtils';

const ENTRY_POST_FALLBACKS = {
  400: 'Invalid roster entry details or roster period mismatch.',
  404: 'Roster, employee, assignment, or process was not found.',
  409: 'An entry already exists for this assignment on the selected date.',
  422: 'One or more entry fields failed validation.',
  500: 'Server error while creating the roster entry.',
};

const ELIGIBILITY_FALLBACKS = {
  400: 'Unable to check eligibility with the supplied process ID or date.',
  404: 'Process ID or Roster ID was not found.',
  422: 'Process ID and Roster Date must be valid.',
  500: 'Server error while checking employee eligibility.',
};

function AddRosterEntryModal({ roster, initialDate = '', onClose, onSuccess }) {
  const periodBounds = getMonthDateBounds(roster.year, roster.month);
  const initialDateCheck = initialDate
    ? validateDateInRosterPeriod(initialDate, roster.month, roster.year)
    : { value: '', error: null };

  const [rosterDate, setRosterDate] = useState(
    initialDateCheck.error ? '' : initialDateCheck.value || ''
  );
  const [scheduleStatus, setScheduleStatus] = useState('Working');
  const [employeeId, setEmployeeId] = useState('');
  const [assignmentId, setAssignmentId] = useState('');
  const [shiftStart, setShiftStart] = useState('');
  const [shiftEnd, setShiftEnd] = useState('');
  const [changedBy, setChangedBy] = useState('');

  const [formError, setFormError] = useState(null);
  const [submitError, setSubmitError] = useState(null);
  const [submitting, setSubmitting] = useState(false);

  const [helperExpandedForNonWorking, setHelperExpandedForNonWorking] =
    useState(false);
  const [processIdInput, setProcessIdInput] = useState('');
  const [checkingEligibility, setCheckingEligibility] = useState(false);
  const [eligibilityError, setEligibilityError] = useState(null);
  const [eligibilityResult, setEligibilityResult] = useState(null);
  const [backupRankByEmployeeId, setBackupRankByEmployeeId] = useState({});

  const isSubmittingRef = useRef(false);
  const submitControllerRef = useRef(null);
  const eligibilityRequestIdRef = useRef(0);
  const eligibilityControllerRef = useRef(null);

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
      if (eligibilityControllerRef.current) {
        eligibilityControllerRef.current.abort();
      }
    };
  }, []);

  const isWorkingStatus = scheduleStatus === 'Working';
  const showEligibilityBody = isWorkingStatus || helperExpandedForNonWorking;
  const periodLabel = `${formatRosterMonthName(roster.month)} ${roster.year}`;

  const handleCheckEligibility = async () => {
    if (submitting) {
      return;
    }

    const dateCheck = validateDateInRosterPeriod(
      rosterDate,
      roster.month,
      roster.year
    );
    if (dateCheck.error || !dateCheck.value) {
      setEligibilityError(
        dateCheck.error ||
          `Select a valid Roster Date within ${periodLabel} before checking eligibility.`
      );
      return;
    }

    const processCheck = parsePositiveInt(processIdInput, 'Process ID', {
      required: true,
    });
    if (processCheck.error || !processCheck.value) {
      setEligibilityError(processCheck.error);
      return;
    }

    if (eligibilityControllerRef.current) {
      eligibilityControllerRef.current.abort();
    }

    const controller = new AbortController();
    eligibilityControllerRef.current = controller;
    const requestId = eligibilityRequestIdRef.current + 1;
    eligibilityRequestIdRef.current = requestId;

    setEligibilityError(null);
    setCheckingEligibility(true);

    try {
      const [eligSettlement, backupSettlement] = await Promise.allSettled([
        getEligibleEmployees(
          {
            process_id: processCheck.value,
            roster_date: dateCheck.value,
            roster_id: roster.roster_id,
          },
          { signal: controller.signal }
        ),
        getBackupRecommendations(
          {
            process_id: processCheck.value,
            roster_date: dateCheck.value,
            roster_id: roster.roster_id,
            limit: 25,
          },
          { signal: controller.signal }
        ),
      ]);

      if (eligSettlement.status === 'rejected') {
        throw eligSettlement.reason;
      }

      if (
        controller.signal.aborted ||
        eligibilityRequestIdRef.current !== requestId
      ) {
        return;
      }

      const rankMap = {};
      if (
        backupSettlement.status === 'fulfilled' &&
        Array.isArray(backupSettlement.value?.eligible_backups)
      ) {
        for (const item of backupSettlement.value.eligible_backups) {
          rankMap[item.employee_id] = item;
        }
      }

      setBackupRankByEmployeeId(rankMap);
      setEligibilityResult(eligSettlement.value);
    } catch (error) {
      if (
        controller.signal.aborted ||
        eligibilityRequestIdRef.current !== requestId
      ) {
        return;
      }
      const parsed = parseRosterApiError(error, {
        fallbackMessages: ELIGIBILITY_FALLBACKS,
      });
      if (parsed.isCanceled) {
        return;
      }
      setEligibilityError(parsed.message);
      setEligibilityResult(null);
      setBackupRankByEmployeeId({});
    } finally {
      if (
        !controller.signal.aborted &&
        eligibilityRequestIdRef.current === requestId
      ) {
        setCheckingEligibility(false);
      }
    }
  };

  const handleSelectEligibleEmployee = (eligibleItem) => {
    setEmployeeId(String(eligibleItem.employee_id));
    setAssignmentId(String(eligibleItem.assignment_id));
    setFormError(null);
    setSubmitError(null);
  };

  const validateBeforeSubmit = () => {
    const dateCheck = validateDateInRosterPeriod(
      rosterDate,
      roster.month,
      roster.year
    );
    if (dateCheck.error || !dateCheck.value) {
      return { payload: null, error: dateCheck.error };
    }

    if (!ALLOWED_SCHEDULE_STATUSES.has(scheduleStatus)) {
      return {
        payload: null,
        error: 'Select a valid Schedule Status.',
      };
    }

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

    if (shiftStart && shiftEnd && shiftEnd <= shiftStart) {
      return {
        payload: null,
        error: 'Shift End must be later than Shift Start when both are provided.',
      };
    }

    const trimmedChangedBy = changedBy.trim();
    if (trimmedChangedBy.length > 100) {
      return {
        payload: null,
        error: 'Changed By cannot exceed 100 characters.',
      };
    }

    return {
      payload: {
        roster_id: roster.roster_id,
        employee_id: employeeCheck.value,
        assignment_id: assignmentCheck.value,
        roster_date: dateCheck.value,
        schedule_status: scheduleStatus,
        shift_start: shiftStart || null,
        shift_end: shiftEnd || null,
        changed_by: trimmedChangedBy || null,
      },
      error: null,
    };
  };

  const handleSubmit = async (event) => {
    event.preventDefault();

    if (isSubmittingRef.current || submitting) {
      return;
    }

    const validation = validateBeforeSubmit();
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
      const createdEntry = await createRosterEntry(validation.payload, {
        signal: controller.signal,
      });
      if (controller.signal.aborted) {
        return;
      }
      isSubmittingRef.current = false;
      setSubmitting(false);
      onSuccess(createdEntry);
    } catch (error) {
      isSubmittingRef.current = false;
      setSubmitting(false);
      if (controller.signal.aborted) {
        return;
      }
      const parsed = parseRosterApiError(error, {
        fallbackMessages: ENTRY_POST_FALLBACKS,
      });
      if (parsed.isCanceled) {
        return;
      }
      setSubmitError(parsed.message);
    }
  };

  const dateMismatchWithEligibility =
    eligibilityResult &&
    rosterDate &&
    eligibilityResult.roster_date !== rosterDate;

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
        aria-labelledby="add-roster-entry-title"
        className="flex max-h-[92vh] w-full max-w-2xl flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xl"
      >
        <div className="flex items-start justify-between gap-4 border-b border-slate-200 px-6 py-4">
          <div>
            <div className="flex items-center gap-2">
              <PlusCircle className="h-5 w-5 text-blue-600" />
              <h2
                id="add-roster-entry-title"
                className="text-lg font-bold text-slate-900"
              >
                Add Roster Entry
              </h2>
            </div>
            <div className="mt-2 flex flex-wrap items-center gap-2 text-xs">
              <span className="inline-flex items-center rounded-full border border-slate-200 bg-slate-50 px-2.5 py-0.5 font-semibold text-slate-700 tabular-nums">
                Roster #{roster.roster_id}
              </span>
              <span className="inline-flex items-center rounded-full border border-slate-200 bg-white px-2.5 py-0.5 font-medium text-slate-700">
                {periodLabel}
              </span>
              <span className="inline-flex items-center rounded-full border border-slate-200 bg-white px-2.5 py-0.5 font-medium text-slate-700 tabular-nums">
                Version v{roster.version}
              </span>
              <span className="inline-flex items-center rounded-full border border-amber-200 bg-amber-50 px-2.5 py-0.5 font-semibold text-amber-800">
                {roster.roster_status}
              </span>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            disabled={submitting}
            aria-label="Close Add Roster Entry dialog"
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

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div className="flex flex-col gap-1.5">
                <label
                  htmlFor="add-entry-roster-date"
                  className="text-xs font-semibold uppercase tracking-wide text-slate-600"
                >
                  Roster Date <span className="text-rose-600">*</span>
                </label>
                <div className="relative">
                  <Calendar className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                  <input
                    id="add-entry-roster-date"
                    type="date"
                    min={periodBounds?.min}
                    max={periodBounds?.max}
                    value={rosterDate}
                    onChange={(event) => {
                      setRosterDate(event.target.value);
                      setFormError(null);
                      setSubmitError(null);
                      setEligibilityError(null);
                    }}
                    disabled={submitting}
                    required
                    className="h-10 w-full rounded-lg border border-slate-200 bg-white pl-9 pr-3 text-sm text-slate-800 outline-none transition focus:border-blue-600 focus:ring-2 focus:ring-blue-100 disabled:cursor-not-allowed disabled:bg-slate-50"
                  />
                </div>
                {periodBounds && (
                  <p className="text-xs text-slate-500">
                    Valid range: {periodBounds.min} to {periodBounds.max}
                  </p>
                )}
              </div>

              <div className="flex flex-col gap-1.5">
                <label
                  htmlFor="add-entry-status"
                  className="text-xs font-semibold uppercase tracking-wide text-slate-600"
                >
                  Schedule Status <span className="text-rose-600">*</span>
                </label>
                <select
                  id="add-entry-status"
                  value={scheduleStatus}
                  onChange={(event) => {
                    setScheduleStatus(event.target.value);
                    setFormError(null);
                    setSubmitError(null);
                  }}
                  disabled={submitting}
                  className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm font-medium text-slate-800 outline-none transition focus:border-blue-600 focus:ring-2 focus:ring-blue-100 disabled:cursor-not-allowed disabled:bg-slate-50"
                >
                  {SCHEDULE_STATUS_OPTIONS.map((statusOption) => (
                    <option key={statusOption} value={statusOption}>
                      {statusOption}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            {/* Check Eligibility Helper */}
            <section className="rounded-xl border border-sky-200 bg-sky-50/45 p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <UserCheck className="h-4 w-4 text-sky-600" />
                  <h3 className="text-sm font-bold text-slate-900">
                    Check Eligibility Helper
                  </h3>
                  {!isWorkingStatus && (
                    <span className="rounded-full border border-slate-200 bg-white px-2 py-0.5 text-[11px] font-medium text-slate-600">
                      Optional for {scheduleStatus}
                    </span>
                  )}
                </div>

                {!isWorkingStatus && (
                  <button
                    type="button"
                    onClick={() =>
                      setHelperExpandedForNonWorking((prev) => !prev)
                    }
                    className="inline-flex cursor-pointer items-center gap-1 text-xs font-semibold text-blue-700 hover:underline"
                  >
                    <span>
                      {helperExpandedForNonWorking ? 'Hide' : 'Show Helper'}
                    </span>
                    {helperExpandedForNonWorking ? (
                      <ChevronUp className="h-3.5 w-3.5" />
                    ) : (
                      <ChevronDown className="h-3.5 w-3.5" />
                    )}
                  </button>
                )}
              </div>

              {showEligibilityBody && (
                <div className="mt-3 space-y-3">
                  <p className="text-xs text-slate-600">
                    Enter a Process ID to check eligible employees for Roster #
                    {roster.roster_id} on the selected Roster Date. Clicking an
                    employee fills Employee ID and Assignment ID below.
                  </p>

                  <div className="flex flex-wrap items-end gap-2.5">
                    <div className="flex flex-col gap-1">
                      <label
                        htmlFor="eligibility-process-id"
                        className="text-xs font-semibold uppercase tracking-wide text-slate-500"
                      >
                        Process ID
                      </label>
                      <input
                        id="eligibility-process-id"
                        type="number"
                        min={1}
                        step={1}
                        placeholder="e.g. 1"
                        value={processIdInput}
                        onChange={(event) => {
                          setProcessIdInput(event.target.value);
                          setEligibilityError(null);
                        }}
                        disabled={submitting || checkingEligibility}
                        className="h-9 w-36 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800 tabular-nums outline-none transition focus:border-blue-600 focus:ring-2 focus:ring-blue-100 disabled:cursor-not-allowed disabled:bg-slate-50"
                      />
                    </div>

                    <button
                      type="button"
                      onClick={handleCheckEligibility}
                      disabled={submitting || checkingEligibility}
                      className="inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-lg border border-sky-300 bg-white px-3.5 text-xs font-semibold text-sky-800 transition hover:bg-sky-50 disabled:cursor-not-allowed disabled:opacity-60"
                    >
                      {checkingEligibility ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      ) : (
                        <Search className="h-3.5 w-3.5" />
                      )}
                      <span>
                        {checkingEligibility
                          ? 'Checking...'
                          : 'Check Eligibility & Backups'}
                      </span>
                    </button>
                  </div>

                  {eligibilityError && (
                    <div
                      role="alert"
                      className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs font-medium text-rose-700"
                    >
                      {eligibilityError}
                    </div>
                  )}

                  {eligibilityResult && (
                    <div className="space-y-2.5 rounded-lg border border-slate-200 bg-white p-3">
                      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-semibold text-slate-900 tabular-nums">
                            Process #{eligibilityResult.process_id}
                          </span>
                          <span className="rounded-full border border-slate-200 bg-slate-50 px-2 py-0.5 font-medium text-slate-700 tabular-nums">
                            Required: {eligibilityResult.required_staff}
                          </span>
                          <span className="rounded-full border border-emerald-200 bg-emerald-50 px-2 py-0.5 font-semibold text-emerald-700 tabular-nums">
                            Eligible: {eligibilityResult.eligible_count}
                          </span>
                          {!eligibilityResult.process_operational && (
                            <span className="rounded-full border border-amber-200 bg-amber-50 px-2 py-0.5 font-semibold text-amber-800">
                              Process Not Operational
                            </span>
                          )}
                          {eligibilityResult.is_public_holiday && (
                            <span className="rounded-full border border-indigo-200 bg-indigo-50 px-2 py-0.5 font-semibold text-indigo-700">
                              Holiday:{' '}
                              {eligibilityResult.holiday_name || 'Public Holiday'}
                            </span>
                          )}
                        </div>
                      </div>

                      {dateMismatchWithEligibility && (
                        <p className="text-xs font-medium text-amber-700">
                          Showing eligibility results for{' '}
                          {eligibilityResult.roster_date}. Click Check
                          Eligibility to update for {rosterDate}.
                        </p>
                      )}

                      <p className="text-xs text-slate-600">
                        {eligibilityResult.message}
                      </p>

                      {eligibilityResult.eligible_employees?.length > 0 ? (
                        <div className="max-h-44 overflow-y-auto rounded-lg border border-slate-200">
                          <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
                            <thead className="bg-slate-50 font-semibold uppercase tracking-wide text-slate-500">
                              <tr>
                                <th className="px-3 py-2">Emp ID</th>
                                <th className="px-3 py-2">Code</th>
                                <th className="px-3 py-2">Full Name</th>
                                <th className="px-3 py-2">Backup Rank</th>
                                <th className="px-3 py-2">Assignment ID</th>
                                <th className="px-3 py-2 text-right">Select</th>
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-slate-100 bg-white">
                              {[...eligibilityResult.eligible_employees]
                                .sort((a, b) => {
                                  const rankA = backupRankByEmployeeId[a.employee_id]?.fairness_rank ?? 9999;
                                  const rankB = backupRankByEmployeeId[b.employee_id]?.fairness_rank ?? 9999;
                                  return rankA - rankB;
                                })
                                .map((emp) => {
                                  const isSelected =
                                    String(employeeId).trim() ===
                                      String(emp.employee_id) &&
                                    String(assignmentId).trim() ===
                                      String(emp.assignment_id);
                                  const backupInfo = backupRankByEmployeeId[emp.employee_id];

                                  return (
                                    <tr
                                      key={`${emp.employee_id}-${emp.assignment_id}`}
                                      className={
                                        isSelected
                                          ? 'bg-blue-50/70'
                                          : 'hover:bg-slate-50'
                                      }
                                    >
                                      <td className="px-3 py-2 font-medium text-slate-800 tabular-nums">
                                        #{emp.employee_id}
                                      </td>
                                      <td className="px-3 py-2 text-slate-700">
                                        {emp.employee_code}
                                      </td>
                                      <td className="px-3 py-2 font-medium text-slate-900">
                                        {emp.full_name}
                                      </td>
                                      <td className="px-3 py-2">
                                        {backupInfo ? (
                                          <span
                                            title={(backupInfo.match_reasons || []).join(' · ')}
                                            className="inline-flex items-center gap-1 rounded-full border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-[11px] font-semibold text-emerald-700 tabular-nums"
                                          >
                                            #{backupInfo.fairness_rank} · {backupInfo.suitability_score}/100
                                          </span>
                                        ) : (
                                          <span className="text-[11px] text-slate-400">Eligible</span>
                                        )}
                                      </td>
                                      <td className="px-3 py-2 font-medium text-slate-800 tabular-nums">
                                        #{emp.assignment_id}
                                      </td>
                                      <td className="px-3 py-2 text-right">
                                        <button
                                          type="button"
                                          onClick={() =>
                                            handleSelectEligibleEmployee(emp)
                                          }
                                          disabled={submitting}
                                          className={`inline-flex cursor-pointer items-center gap-1 rounded-md px-2.5 py-1 text-xs font-semibold transition ${
                                            isSelected
                                              ? 'bg-blue-600 text-white'
                                              : 'border border-blue-200 bg-blue-50 text-blue-700 hover:bg-blue-100'
                                          }`}
                                        >
                                          {isSelected && (
                                            <Check className="h-3 w-3" />
                                          )}
                                          <span>
                                            {isSelected ? 'Selected' : 'Select'}
                                          </span>
                                        </button>
                                      </td>
                                    </tr>
                                  );
                                })}
                            </tbody>
                          </table>
                        </div>
                      ) : (
                        <div className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-600">
                          No eligible employees were returned for this process
                          and date.
                          {eligibilityResult.excluded_employees?.length > 0 &&
                            ` (${eligibilityResult.excluded_employees.length} excluded)`}
                        </div>
                      )}

                      <p className="flex items-start gap-1.5 text-[11px] text-slate-500">
                        <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-slate-400" />
                        <span>
                          Eligibility results are advisory. Submitting the form
                          performs authoritative validation on the backend.
                        </span>
                      </p>
                    </div>
                  )}
                </div>
              )}
            </section>

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div className="flex flex-col gap-1.5">
                <label
                  htmlFor="add-entry-employee-id"
                  className="text-xs font-semibold uppercase tracking-wide text-slate-600"
                >
                  Employee ID <span className="text-rose-600">*</span>
                </label>
                <input
                  id="add-entry-employee-id"
                  type="number"
                  min={1}
                  step={1}
                  placeholder="Enter positive integer"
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
                  htmlFor="add-entry-assignment-id"
                  className="text-xs font-semibold uppercase tracking-wide text-slate-600"
                >
                  Assignment ID <span className="text-rose-600">*</span>
                </label>
                <input
                  id="add-entry-assignment-id"
                  type="number"
                  min={1}
                  step={1}
                  placeholder="Enter positive integer"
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
                  htmlFor="add-entry-shift-start"
                  className="text-xs font-semibold uppercase tracking-wide text-slate-600"
                >
                  Shift Start <span className="text-slate-400">(Optional)</span>
                </label>
                <input
                  id="add-entry-shift-start"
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
                <label
                  htmlFor="add-entry-shift-end"
                  className="text-xs font-semibold uppercase tracking-wide text-slate-600"
                >
                  Shift End <span className="text-slate-400">(Optional)</span>
                </label>
                <input
                  id="add-entry-shift-end"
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
                htmlFor="add-entry-changed-by"
                className="text-xs font-semibold uppercase tracking-wide text-slate-600"
              >
                Changed By <span className="text-slate-400">(Optional)</span>
              </label>
              <input
                id="add-entry-changed-by"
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
                <PlusCircle className="h-4 w-4" />
              )}
              <span>{submitting ? 'Saving Entry...' : 'Save Entry'}</span>
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

export default AddRosterEntryModal;
