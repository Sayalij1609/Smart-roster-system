import { useEffect, useRef, useState } from 'react';
import {
  AlertCircle,
  CalendarDays,
  CheckCircle2,
  Info,
  Loader2,
  Sparkles,
  Users,
} from 'lucide-react';
import MasterModalShell from '../master/MasterModalShell';
import {
  generateAndSaveRoster,
  getMonthlyPreview,
  parseRosterApiError,
} from '../../services/rosterService';
import { formatRosterMonthName } from '../../utils/rosterUtils';

const PREVIEW_FALLBACKS = {
  400: 'Monthly preview requires an eligible Draft roster for this period.',
  404: 'Target Draft roster could not be found.',
  409: 'This Draft roster already contains saved roster entries. Clear saved entries or create a new Draft version to preview allocations.',
  422: 'Month, year, or roster ID parameters failed validation.',
  500: 'Server error while generating monthly roster preview.',
};

const GENERATE_FALLBACKS = {
  400: 'Auto-generation can only save entries into a Draft roster with valid shift times.',
  404: 'Target Draft roster could not be found.',
  409: 'This Draft roster already contains saved entries. Clear existing entries or create a new Draft version first.',
  422: 'Generation parameters failed validation.',
  500: 'Server error while generating and saving roster entries.',
};

function MonthlyPreviewModal({ roster, initialStrategy = null, onClose, onGenerated }) {
  const [state, setState] = useState({
    loadedId: null,
    preview: null,
    error: null,
  });
  const [onlyOperationalDays, setOnlyOperationalDays] = useState(true);
  const [weeklyOffMode, setWeeklyOffMode] = useState(
    () => initialStrategy?.weeklyOffMode || 'strict_rules'
  );
  const [weeklyOffsPerWeek, setWeeklyOffsPerWeek] = useState(
    () => initialStrategy?.weeklyOffsPerWeek ?? 1
  );
  const [usePreferences, setUsePreferences] = useState(
    () => initialStrategy?.usePreferences ?? true
  );
  const [shiftStart, setShiftStart] = useState('');
  const [shiftEnd, setShiftEnd] = useState('');
  const [changedBy, setChangedBy] = useState('');
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState(null);
  const [retryNonce, setRetryNonce] = useState(0);
  const saveControllerRef = useRef(null);

  useEffect(() => {
    return () => {
      if (saveControllerRef.current) {
        saveControllerRef.current.abort();
      }
    };
  }, []);

  const activePreviewKey = roster?.roster_id
    ? `${roster.roster_id}:${weeklyOffMode}:${weeklyOffsPerWeek}:${usePreferences}:${retryNonce}`
    : null;

  useEffect(() => {
    if (!roster?.roster_id || !activePreviewKey) {
      return undefined;
    }

    let ignore = false;
    const controller = new AbortController();

    getMonthlyPreview(roster.month, roster.year, roster.roster_id, {
      signal: controller.signal,
      weekly_off_mode: weeklyOffMode,
      weekly_offs_per_week: weeklyOffsPerWeek,
      use_preferences: usePreferences,
    })
      .then((data) => {
        if (ignore) {
          return;
        }
        setState({
          loadedId: activePreviewKey,
          preview: data,
          error: null,
        });
      })
      .catch((error) => {
        if (ignore) {
          return;
        }
        const parsed = parseRosterApiError(error, {
          fallbackMessages: PREVIEW_FALLBACKS,
        });
        if (parsed.isCanceled) {
          return;
        }
        setState({
          loadedId: activePreviewKey,
          preview: null,
          error: parsed,
        });
      });

    return () => {
      ignore = true;
      controller.abort();
    };
  }, [
    roster?.month,
    roster?.roster_id,
    roster?.year,
    activePreviewKey,
    weeklyOffMode,
    weeklyOffsPerWeek,
    usePreferences,
  ]);

  const loading = Boolean(activePreviewKey) && state.loadedId !== activePreviewKey;
  const preview = !loading ? state.preview : null;
  const error = !loading ? state.error : null;

  const visibleDays = (preview?.daily_rosters || []).filter((day) =>
    onlyOperationalDays ? day.is_operational_day : true
  );

  const canCommitSave =
    !loading &&
    !error &&
    !saving &&
    Boolean(preview) &&
    Number(preview?.total_assigned_staff ?? 0) > 0;

  const handleGenerateAndSave = async () => {
    if (!canCommitSave || !roster?.roster_id) {
      return;
    }

    if (shiftStart && shiftEnd && shiftEnd <= shiftStart) {
      setSaveError('Shift End must be later than Shift Start.');
      return;
    }

    setSaveError(null);
    setSaving(true);

    if (saveControllerRef.current) {
      saveControllerRef.current.abort();
    }
    const controller = new AbortController();
    saveControllerRef.current = controller;

    try {
      const result = await generateAndSaveRoster(
        roster.roster_id,
        {
          shift_start: shiftStart || null,
          shift_end: shiftEnd || null,
          changed_by: changedBy.trim() || null,
          weekly_off_mode: weeklyOffMode,
          weekly_offs_per_week: weeklyOffsPerWeek,
          use_preferences: usePreferences,
        },
        { signal: controller.signal }
      );
      setSaving(false);
      onGenerated?.(result);
    } catch (err) {
      const parsed = parseRosterApiError(err, {
        fallbackMessages: GENERATE_FALLBACKS,
      });
      if (parsed.isCanceled) {
        return;
      }
      setSaving(false);
      setSaveError(parsed.message);
    }
  };

  return (
    <MasterModalShell
      title={`Monthly Auto-Generation — ${formatRosterMonthName(roster.month)} ${roster.year}`}
      subtitle={`Roster #${roster.roster_id} · v${roster.version} (${roster.roster_status})`}
      icon={Sparkles}
      busy={saving}
      maxWidthClass="max-w-4xl"
      onClose={onClose}
      footer={
        <div className="flex w-full flex-wrap items-center justify-between gap-2.5">
          <span className="text-xs text-slate-500">
            {preview
              ? `Ready to commit ${preview.total_assigned_staff} auto-generated Working entries with CREATE audit logs.`
              : 'Inspect allocation preview before saving.'}
          </span>

          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={onClose}
              disabled={saving}
              className="inline-flex h-9 cursor-pointer items-center rounded-lg border border-slate-200 bg-white px-4 text-sm font-medium text-slate-700 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
            >
              Close
            </button>

            <button
              type="button"
              onClick={handleGenerateAndSave}
              disabled={!canCommitSave}
              className="inline-flex h-9 cursor-pointer items-center gap-2 rounded-xl bg-gradient-to-r from-blue-600 to-indigo-600 px-4 text-sm font-semibold text-white shadow-xs transition hover:from-blue-700 hover:to-indigo-700 disabled:cursor-not-allowed disabled:opacity-55"
            >
              {saving ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Sparkles className="h-4 w-4" />
              )}
              <span>
                {saving
                  ? 'Generating & Saving...'
                  : `Generate & Save (${preview?.total_assigned_staff ?? 0} Entries)`}
              </span>
            </button>
          </div>
        </div>
      }
    >
      <div className="space-y-4">
        <div className="flex items-start gap-2.5 rounded-xl border border-sky-200 bg-sky-50 px-4 py-3 text-xs text-sky-900">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-sky-600" />
          <p className="leading-relaxed">
            Review the balanced daily allocations calculated for this empty Draft
            roster below, optionally set default shift times, and click{' '}
            <strong>Generate &amp; Save</strong> to commit all shifts with full
            change audit history.
          </p>
        </div>

        {saveError ? (
          <div
            role="alert"
            className="flex items-start gap-2.5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800"
          >
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
            <p className="leading-relaxed">{saveError}</p>
          </div>
        ) : null}

        {!loading && !error && preview ? (
          <div className="space-y-3 rounded-xl border border-slate-200 bg-slate-50/70 p-3.5">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <div>
                <label
                  htmlFor="gen-weekly-off-mode"
                  className="mb-1 block text-[11px] font-semibold tracking-wide text-slate-600 uppercase"
                >
                  Weekly Off Strategy
                </label>
                <select
                  id="gen-weekly-off-mode"
                  value={weeklyOffMode}
                  onChange={(e) => setWeeklyOffMode(e.target.value)}
                  disabled={saving}
                  className="h-9 w-full rounded-lg border border-slate-200 bg-white px-2.5 text-xs font-medium text-slate-800 outline-none focus:border-blue-600 focus:ring-2 focus:ring-blue-100"
                >
                  <option value="strict_rules">Strict Availability Rules</option>
                  <option value="fair_rotating">Fair Rotating Weekly &amp; Weekend Offs</option>
                </select>
              </div>

              <div>
                <label
                  htmlFor="gen-offs-per-week"
                  className="mb-1 block text-[11px] font-semibold tracking-wide text-slate-600 uppercase"
                >
                  Rotating Offs / Week
                </label>
                <select
                  id="gen-offs-per-week"
                  value={String(weeklyOffsPerWeek)}
                  onChange={(e) => setWeeklyOffsPerWeek(Number(e.target.value))}
                  disabled={saving || weeklyOffMode !== 'fair_rotating'}
                  className="h-9 w-full rounded-lg border border-slate-200 bg-white px-2.5 text-xs font-medium text-slate-800 outline-none focus:border-blue-600 disabled:bg-slate-100 disabled:text-slate-400"
                >
                  <option value="1">1 Rotating Rest Day / Week</option>
                  <option value="2">2 Rotating Rest Days / Week</option>
                </select>
              </div>

              <div className="flex items-end pb-1">
                <label className="inline-flex cursor-pointer items-center gap-2 text-xs font-semibold text-slate-700">
                  <input
                    type="checkbox"
                    checked={usePreferences}
                    onChange={(e) => setUsePreferences(e.target.checked)}
                    disabled={saving}
                    className="h-4 w-4 rounded border-slate-300 text-blue-600 focus:ring-blue-500"
                  />
                  <span>Weight Employee Preferences</span>
                </label>
              </div>
            </div>

            <div className="grid grid-cols-1 gap-3 border-t border-slate-200/80 pt-3 sm:grid-cols-3">
              <div>
                <label
                  htmlFor="gen-shift-start"
                  className="mb-1 block text-[11px] font-semibold tracking-wide text-slate-600 uppercase"
                >
                  Shift Start (Optional)
                </label>
                <input
                  id="gen-shift-start"
                  type="time"
                  value={shiftStart}
                  onChange={(e) => {
                    setSaveError(null);
                    setShiftStart(e.target.value);
                  }}
                  disabled={saving}
                  className="h-9 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800 tabular-nums outline-none transition focus:border-blue-600 focus:ring-2 focus:ring-blue-100 disabled:bg-slate-100"
                />
              </div>

              <div>
                <label
                  htmlFor="gen-shift-end"
                  className="mb-1 block text-[11px] font-semibold tracking-wide text-slate-600 uppercase"
                >
                  Shift End (Optional)
                </label>
                <input
                  id="gen-shift-end"
                  type="time"
                  value={shiftEnd}
                  onChange={(e) => {
                    setSaveError(null);
                    setShiftEnd(e.target.value);
                  }}
                  disabled={saving}
                  className="h-9 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800 tabular-nums outline-none transition focus:border-blue-600 focus:ring-2 focus:ring-blue-100 disabled:bg-slate-100"
                />
              </div>

              <div>
                <label
                  htmlFor="gen-changed-by"
                  className="mb-1 block text-[11px] font-semibold tracking-wide text-slate-600 uppercase"
                >
                  Generated By (Optional)
                </label>
                <input
                  id="gen-changed-by"
                  type="text"
                  maxLength={100}
                  placeholder="e.g. ops_manager"
                  value={changedBy}
                  onChange={(e) => {
                    setSaveError(null);
                    setChangedBy(e.target.value);
                  }}
                  disabled={saving}
                  className="h-9 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800 outline-none transition focus:border-blue-600 focus:ring-2 focus:ring-blue-100 disabled:bg-slate-100"
                />
              </div>
            </div>
          </div>
        ) : null}

        {loading ? (
          <div className="flex flex-col items-center justify-center gap-2.5 rounded-xl border border-slate-200 py-14 text-slate-500">
            <Loader2 className="h-6 w-6 animate-spin text-blue-600" />
            <p className="text-sm font-medium">
              Computing monthly roster allocation preview...
            </p>
          </div>
        ) : error ? (
          <div
            role="alert"
            className="flex flex-col gap-3 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3.5 text-sm text-rose-800 sm:flex-row sm:items-center sm:justify-between"
          >
            <div className="flex items-start gap-2.5">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
              <div>
                <p className="font-semibold text-rose-900">
                  Preview not available
                </p>
                <p className="mt-0.5 leading-relaxed">{error.message}</p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => setRetryNonce((prev) => prev + 1)}
              className="shrink-0 rounded-lg border border-rose-300 bg-white px-3 py-1.5 text-xs font-semibold text-rose-900 transition hover:bg-rose-100"
            >
              Retry Preview
            </button>
          </div>
        ) : preview ? (
          <div className="space-y-4">
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-3.5">
                <p className="text-xs font-semibold text-slate-500 uppercase">
                  Operational Days
                </p>
                <p className="mt-1 text-lg font-bold text-slate-900 tabular-nums">
                  {preview.total_operational_days} / {preview.total_days}
                </p>
              </div>
              <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-3.5">
                <p className="text-xs font-semibold text-slate-500 uppercase">
                  Required Slots
                </p>
                <p className="mt-1 text-lg font-bold text-slate-900 tabular-nums">
                  {preview.total_required_staff}
                </p>
              </div>
              <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-3.5">
                <p className="text-xs font-semibold text-slate-500 uppercase">
                  Allocated Staff
                </p>
                <p className="mt-1 text-lg font-bold text-emerald-700 tabular-nums">
                  {preview.total_assigned_staff}
                </p>
              </div>
              <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-3.5">
                <p className="text-xs font-semibold text-slate-500 uppercase">
                  Total Shortage
                </p>
                <p
                  className={`mt-1 text-lg font-bold tabular-nums ${
                    preview.total_shortage > 0 ? 'text-amber-700' : 'text-emerald-700'
                  }`}
                >
                  {preview.total_shortage}
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2 text-xs font-medium text-slate-700">
                <CheckCircle2
                  className={`h-4 w-4 ${
                    preview.is_fully_staffed ? 'text-emerald-600' : 'text-amber-600'
                  }`}
                />
                <span>
                  {preview.is_fully_staffed
                    ? 'All operational processes meet required minimum staffing in preview.'
                    : 'Preview highlights staffing shortages where eligible staff were insufficient.'}
                </span>
                {preview.weekly_off_equity ? (
                  <span className="rounded-full border border-blue-200 bg-blue-50 px-2.5 py-0.5 text-[11px] font-semibold text-blue-700 tabular-nums">
                    Shift Spread: {preview.weekly_off_equity.min_working_days}–{preview.weekly_off_equity.max_working_days}d · Rotating Rests: {preview.weekly_off_equity.total_rotating_rest_days}
                  </span>
                ) : null}
                {preview.preference_fit_pct !== null && preview.preference_fit_pct !== undefined ? (
                  <span className="rounded-full border border-teal-200 bg-teal-50 px-2.5 py-0.5 text-[11px] font-semibold text-teal-700 tabular-nums">
                    Preference Fit: {preview.preference_fit_pct}%
                  </span>
                ) : null}
              </div>

              <label className="inline-flex cursor-pointer items-center gap-2 text-xs font-medium text-slate-700">
                <input
                  type="checkbox"
                  checked={onlyOperationalDays}
                  onChange={(e) => setOnlyOperationalDays(e.target.checked)}
                  className="h-4 w-4 rounded border-slate-300 text-blue-600 focus:ring-blue-500"
                />
                <span>Show operational days only</span>
              </label>
            </div>

            {visibleDays.length === 0 ? (
              <div className="rounded-xl border border-dashed border-slate-200 px-4 py-8 text-center text-sm text-slate-500">
                No operational days match active process staffing rules for this month.
              </div>
            ) : (
              <div className="space-y-3">
                {visibleDays.map((day) => (
                  <div
                    key={day.date}
                    className="overflow-hidden rounded-xl border border-slate-200 bg-white"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 bg-slate-50 px-4 py-2.5 text-xs">
                      <div className="flex items-center gap-2 font-semibold text-slate-900 tabular-nums">
                        <CalendarDays className="h-4 w-4 text-blue-600" />
                        <span>{day.date}</span>
                      </div>
                      <div className="flex flex-wrap items-center gap-3 text-slate-600 tabular-nums">
                        <span>Required: {day.total_required_staff}</span>
                        <span>Assigned: {day.total_assigned_staff}</span>
                        <span
                          className={
                            day.total_shortage > 0
                              ? 'font-semibold text-amber-700'
                              : 'font-semibold text-emerald-700'
                          }
                        >
                          Shortage: {day.total_shortage}
                        </span>
                      </div>
                    </div>

                    {day.processes.length === 0 ? (
                      <p className="px-4 py-3 text-xs text-slate-500">
                        Non-operational date across active process rules.
                      </p>
                    ) : (
                      <div className="divide-y divide-slate-100">
                        {day.processes.map((proc) => (
                          <div key={proc.process_id} className="px-4 py-3 text-xs">
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <span className="font-semibold text-slate-900">
                                {proc.process_name || `Process #${proc.process_id}`}
                              </span>
                              <span className="text-slate-600 tabular-nums">
                                Assigned {proc.assigned_staff}/{proc.required_staff}
                                {proc.shortage > 0 ? ` (Short ${proc.shortage})` : ''}
                              </span>
                            </div>

                            {proc.assigned_employees &&
                            proc.assigned_employees.length > 0 ? (
                              <div className="mt-2 flex flex-wrap gap-1.5">
                                {proc.assigned_employees.map((emp) => (
                                  <span
                                    key={`${proc.process_id}-${emp.employee_id}-${emp.assignment_id}`}
                                    className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-slate-50 px-2 py-0.5 text-[11px] font-medium text-slate-700"
                                  >
                                    <Users className="h-3 w-3 text-teal-600" />
                                    <span>{emp.employee_name}</span>
                                    <span className="text-slate-400">
                                      (A#{emp.assignment_id})
                                    </span>
                                  </span>
                                ))}
                              </div>
                            ) : (
                              <p className="mt-1 text-slate-400">
                                No eligible employees available to allocate.
                              </p>
                            )}
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        ) : null}
      </div>
    </MasterModalShell>
  );
}

export default MonthlyPreviewModal;
