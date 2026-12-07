import { Fragment, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Eye,
  Lightbulb,
  Loader2,
  Sparkles,
  UserCheck,
  XCircle,
} from 'lucide-react';
import {
  explainConflict,
  explainValidationRun,
  parseRosterApiError,
} from '../../services/rosterService';
import { formatRosterMonthName } from '../../utils/rosterUtils';
import PlainAiNarrative from '../common/PlainAiNarrative';

function getValidationStatusMeta(statusText) {
  const normalized = String(statusText || '').toLowerCase();
  if (normalized === 'passed') {
    return {
      badge: 'border-emerald-200 bg-emerald-50 text-emerald-700',
      Icon: CheckCircle2,
      iconColor: 'text-emerald-600',
      note: 'All checked entries and process staffing requirements passed with 0 errors and 0 warnings.',
    };
  }
  if (normalized === 'passed with warnings') {
    return {
      badge: 'border-amber-200 bg-amber-50 text-amber-800',
      Icon: AlertTriangle,
      iconColor: 'text-amber-600',
      note: 'Validation passed with warnings (0 blocking errors). Review staffing shortages or warning items below.',
    };
  }
  return {
    badge: 'border-rose-200 bg-rose-50 text-rose-700',
    Icon: XCircle,
    iconColor: 'text-rose-600',
    note: 'Validation failed due to one or more ERROR-level rule or eligibility violations.',
  };
}

function formatTimestamp(isoString) {
  if (!isoString) {
    return '—';
  }
  const parsed = new Date(isoString);
  return Number.isNaN(parsed.getTime()) ? isoString : parsed.toLocaleString();
}

function ProcessStaffingRows({ staffingList }) {
  if (!staffingList || staffingList.length === 0) {
    return (
      <p className="text-xs text-slate-500">
        No active operational processes were evaluated for this day.
      </p>
    );
  }

  return (
    <div className="overflow-x-auto rounded-lg border border-slate-200">
      <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
        <thead className="bg-slate-50 font-semibold uppercase tracking-wide text-slate-500">
          <tr>
            <th className="px-3 py-2">Process</th>
            <th className="px-3 py-2">Brand ID</th>
            <th className="px-3 py-2 text-right">Required</th>
            <th className="px-3 py-2 text-right">Assigned Valid</th>
            <th className="px-3 py-2 text-right">Shortage</th>
            <th className="px-3 py-2">Status</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100 bg-white tabular-nums">
          {staffingList.map((proc) => (
            <tr key={`${proc.process_id}-${proc.brand_id}`}>
              <td className="px-3 py-2 font-medium text-slate-900">
                {proc.process_name}{' '}
                <span className="text-slate-500">(#{proc.process_id})</span>
              </td>
              <td className="px-3 py-2 text-slate-700">#{proc.brand_id}</td>
              <td className="px-3 py-2 text-right font-medium text-slate-800">
                {proc.required_staff}
              </td>
              <td className="px-3 py-2 text-right font-medium text-slate-800">
                {proc.assigned_valid_staff}
              </td>
              <td
                className={`px-3 py-2 text-right font-semibold ${
                  proc.shortage > 0 ? 'text-amber-700' : 'text-slate-600'
                }`}
              >
                {proc.shortage}
              </td>
              <td className="px-3 py-2">
                {proc.is_sufficient ? (
                  <span className="inline-flex rounded-full border border-emerald-200 bg-emerald-50 px-2 py-0.5 font-semibold text-emerald-700">
                    Sufficient
                  </span>
                ) : (
                  <span className="inline-flex rounded-full border border-amber-200 bg-amber-50 px-2 py-0.5 font-semibold text-amber-800">
                    Shortage ({proc.shortage})
                  </span>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ValidationResultPanel({ result }) {
  const [severityFilter, setSeverityFilter] = useState('ALL');
  const [conflictSearch, setConflictSearch] = useState('');
  const [inspectedConflictId, setInspectedConflictId] = useState(null);
  const [showOnlyIssueDays, setShowOnlyIssueDays] = useState(false);
  const [expandedDayDate, setExpandedDayDate] = useState(null);
  const [explanationsById, setExplanationsById] = useState({});
  const [explainErrorsById, setExplainErrorsById] = useState({});
  const [explainingId, setExplainingId] = useState(null);
  const [explainError, setExplainError] = useState(null);
  const [runSummary, setRunSummary] = useState(null);
  const [explainingRun, setExplainingRun] = useState(false);

  const handleExplainConflict = async (conflictId, { force = false } = {}) => {
    setInspectedConflictId(conflictId);
    setExplainError(null);
    setExplainErrorsById((prev) => {
      if (!prev[conflictId]) {
        return prev;
      }
      const next = { ...prev };
      delete next[conflictId];
      return next;
    });
    if (!force && explanationsById[conflictId]) {
      return;
    }
    setExplainingId(conflictId);
    try {
      const data = await explainConflict(conflictId);
      setExplanationsById((prev) => ({ ...prev, [conflictId]: data }));
    } catch (err) {
      const parsed = parseRosterApiError(err);
      if (!parsed.isCanceled) {
        setExplainError(parsed.message);
        setExplainErrorsById((prev) => ({
          ...prev,
          [conflictId]: parsed.message,
        }));
      }
    } finally {
      setExplainingId(null);
    }
  };

  const handleExplainRun = async () => {
    if (!result?.validation_id || explainingRun) {
      return;
    }
    setExplainError(null);
    setExplainingRun(true);
    try {
      const data = await explainValidationRun(result.validation_id);
      setRunSummary(data);
      const mapped = {};
      for (const item of data?.explanations || []) {
        mapped[item.conflict_id] = item;
      }
      setExplanationsById((prev) => ({ ...prev, ...mapped }));
    } catch (err) {
      const parsed = parseRosterApiError(err);
      if (!parsed.isCanceled) {
        setExplainError(parsed.message);
      }
    } finally {
      setExplainingRun(false);
    }
  };

  const statusMeta = getValidationStatusMeta(result.validation_status);
  const StatusIcon = statusMeta.Icon;
  const isMonthly = result.validation_scope === 'MONTHLY';

  const allConflicts = result.conflicts || [];
  const searchLower = conflictSearch.trim().toLowerCase();

  const filteredConflicts = allConflicts.filter((conflict) => {
    const severityNorm = String(conflict.severity || '').toLowerCase();
    if (severityFilter === 'ERROR' && severityNorm !== 'error') {
      return false;
    }
    if (severityFilter === 'WARNING' && severityNorm !== 'warning') {
      return false;
    }
    if (searchLower) {
      const haystack = [
        conflict.conflict_id,
        conflict.conflict_type,
        conflict.conflict_date,
        conflict.description,
        conflict.employee_id,
        conflict.process_id,
        conflict.roster_entry_id,
      ]
        .filter((part) => part !== null && part !== undefined)
        .join(' ')
        .toLowerCase();
      if (!haystack.includes(searchLower)) {
        return false;
      }
    }
    return true;
  });

  const dailySummaryRows = result.daily_summary || [];
  const filteredDailySummary = showOnlyIssueDays
    ? dailySummaryRows.filter(
        (day) =>
          day.total_conflicts > 0 ||
          day.error_count > 0 ||
          day.warning_count > 0 ||
          (day.process_staffing || []).some((p) => p.shortage > 0)
      )
    : dailySummaryRows;

  return (
    <div className="space-y-6">
      {/* Run Overview Banner */}
      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
          <div>
            <div className="flex flex-wrap items-center gap-2.5">
              <span className="inline-flex items-center rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-semibold text-slate-700 tabular-nums">
                Validation #{result.validation_id}
              </span>
              <span className="inline-flex items-center rounded-full border border-indigo-200 bg-indigo-50 px-2.5 py-1 text-xs font-semibold text-indigo-700">
                {result.validation_scope}
              </span>
              <span
                className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-semibold ${statusMeta.badge}`}
              >
                <StatusIcon className={`h-3.5 w-3.5 ${statusMeta.iconColor}`} />
                <span>{result.validation_status}</span>
              </span>
            </div>

            <h3 className="mt-3 text-base font-semibold text-slate-900">
              {result.message}
            </h3>
            <p className="mt-1 text-xs text-slate-600">{statusMeta.note}</p>
          </div>

          <div className="space-y-1 text-xs text-slate-600 sm:text-right">
            <div>
              <span className="font-semibold text-slate-800">Roster:</span> #
              {result.roster_id}
              {isMonthly &&
                ` (${formatRosterMonthName(result.month)} ${result.year}, ${result.total_days} days)`}
              {!isMonthly && result.validation_date && ` (${result.validation_date})`}
            </div>
            <div>
              <span className="font-semibold text-slate-800">
                Validated By:
              </span>{' '}
              {result.validated_by || 'Not specified'}
            </div>
            <div>
              <span className="font-semibold text-slate-800">
                Validated At:
              </span>{' '}
              {formatTimestamp(result.validated_at)}
            </div>
          </div>
        </div>

        <div className="mt-5 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
          <div className="rounded-lg border border-slate-200 bg-slate-50 px-3.5 py-3">
            <div className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
              Total Entries
            </div>
            <div className="mt-1 text-xl font-bold text-slate-900 tabular-nums">
              {result.total_entries}
            </div>
          </div>

          <div className="rounded-lg border border-slate-200 bg-slate-50 px-3.5 py-3">
            <div className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
              Valid Entries
            </div>
            <div className="mt-1 text-xl font-bold text-emerald-700 tabular-nums">
              {result.valid_entries}
            </div>
          </div>

          <div className="rounded-lg border border-slate-200 bg-slate-50 px-3.5 py-3">
            <div className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
              Invalid Entries
            </div>
            <div className="mt-1 text-xl font-bold text-slate-900 tabular-nums">
              {result.invalid_entries}
            </div>
          </div>

          <div className="rounded-lg border border-rose-200 bg-rose-50 px-3.5 py-3">
            <div className="text-[11px] font-semibold uppercase tracking-wide text-rose-700">
              Errors
            </div>
            <div className="mt-1 text-xl font-bold text-rose-700 tabular-nums">
              {result.error_count}
            </div>
          </div>

          <div className="rounded-lg border border-amber-200 bg-amber-50 px-3.5 py-3">
            <div className="text-[11px] font-semibold uppercase tracking-wide text-amber-800">
              Warnings
            </div>
            <div className="mt-1 text-xl font-bold text-amber-800 tabular-nums">
              {result.warning_count}
            </div>
          </div>

          <div className="rounded-lg border border-slate-200 bg-slate-50 px-3.5 py-3">
            <div className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
              Total Conflicts
            </div>
            <div className="mt-1 text-xl font-bold text-slate-900 tabular-nums">
              {result.total_conflicts}
            </div>
          </div>
        </div>
      </section>

      {/* Conflicts Details */}
      <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xs">
        <div className="flex flex-col gap-3 border-b border-slate-200 px-5 py-4 lg:flex-row lg:items-center lg:justify-between">
          <div>
            <h3 className="text-base font-semibold text-slate-900">
              Conflicts &amp; Diagnostics ({allConflicts.length})
            </h3>
            <p className="mt-0.5 text-xs text-slate-500">
              Errors block validation success; Warnings indicate operational or
              staffing shortages without blocking a pass.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setSeverityFilter('ALL')}
              className={`cursor-pointer rounded-lg border px-3 py-1.5 text-xs font-semibold transition ${
                severityFilter === 'ALL'
                  ? 'border-blue-300 bg-blue-50 text-blue-800'
                  : 'border-slate-200 bg-white text-slate-600 hover:bg-slate-50'
              }`}
            >
              All ({allConflicts.length})
            </button>
            <button
              type="button"
              onClick={() => setSeverityFilter('ERROR')}
              className={`cursor-pointer rounded-lg border px-3 py-1.5 text-xs font-semibold transition ${
                severityFilter === 'ERROR'
                  ? 'border-rose-300 bg-rose-50 text-rose-700'
                  : 'border-slate-200 bg-white text-slate-600 hover:bg-slate-50'
              }`}
            >
              Errors ({result.error_count})
            </button>
            <button
              type="button"
              onClick={() => setSeverityFilter('WARNING')}
              className={`cursor-pointer rounded-lg border px-3 py-1.5 text-xs font-semibold transition ${
                severityFilter === 'WARNING'
                  ? 'border-amber-300 bg-amber-50 text-amber-800'
                  : 'border-slate-200 bg-white text-slate-600 hover:bg-slate-50'
              }`}
            >
              Warnings ({result.warning_count})
            </button>

            <input
              type="text"
              placeholder="Filter type, date, ID..."
              aria-label="Filter conflicts"
              value={conflictSearch}
              onChange={(event) => setConflictSearch(event.target.value)}
              className="h-8 rounded-lg border border-slate-200 bg-white px-2.5 text-xs text-slate-800 outline-none transition focus:border-blue-600 focus:ring-2 focus:ring-blue-100"
            />

            {allConflicts.length > 0 ? (
              <button
                type="button"
                onClick={handleExplainRun}
                disabled={explainingRun}
                className="inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-lg bg-gradient-to-r from-blue-600 to-indigo-600 px-3 text-xs font-semibold text-white shadow-2xs transition hover:from-blue-700 hover:to-indigo-700 disabled:opacity-60"
              >
                {explainingRun ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Sparkles className="h-3.5 w-3.5" />
                )}
                <span>AI Diagnose Run</span>
              </button>
            ) : null}
          </div>
        </div>

        {runSummary ? (
          <div className="border-b border-indigo-100 bg-gradient-to-r from-indigo-50/70 via-blue-50/60 to-sky-50/60 px-5 py-3.5 text-xs text-slate-800">
            <div className="flex flex-wrap items-center gap-2 font-bold text-indigo-900">
              <Sparkles className="h-3.5 w-3.5 text-indigo-600" />
              <span>AI Diagnostic Overview</span>
              <span className="rounded-full border border-indigo-200 bg-white px-2 py-0.5 text-[10px] font-semibold text-indigo-700 uppercase">
                {runSummary.generation_mode === 'groq' ||
                runSummary.generation_mode === 'gemini'
                  ? 'AI Advisor'
                  : 'Smart Diagnostics'}
              </span>
            </div>
            {runSummary.ai_summary ? (
              <div className="mt-2 rounded-lg border border-indigo-100 bg-white/85 px-3.5 py-2.5">
                <PlainAiNarrative text={runSummary.ai_summary} />
              </div>
            ) : null}
            <p className="mt-1 leading-relaxed text-slate-700">
              {runSummary.executive_summary}
            </p>
          </div>
        ) : null}

        {explainError ? (
          <div className="border-b border-rose-200 bg-rose-50 px-5 py-2.5 text-xs font-medium text-rose-800">
            {explainError}
          </div>
        ) : null}

        {filteredConflicts.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-600">
            {allConflicts.length === 0
              ? 'No conflicts were reported for this validation run.'
              : 'No conflicts match the selected severity or search filter.'}
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
              <thead className="bg-slate-50 font-semibold uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="px-4 py-3">Severity</th>
                  <th className="px-4 py-3">Date</th>
                  <th className="px-4 py-3">Conflict Type</th>
                  <th className="px-4 py-3">Affected IDs</th>
                  <th className="px-4 py-3">Description</th>
                  <th className="px-4 py-3">Resolution</th>
                  <th className="px-4 py-3 text-right">Details</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200 bg-white">
                {filteredConflicts.map((conflict) => {
                  const isError =
                    String(conflict.severity || '').toLowerCase() === 'error';
                  const isExpanded =
                    String(inspectedConflictId) ===
                    String(conflict.conflict_id);
                  const isExplainingThis =
                    String(explainingId) === String(conflict.conflict_id);
                  const exp = explanationsById[conflict.conflict_id];
                  const rowExplainError =
                    explainErrorsById[conflict.conflict_id];

                  return (
                    <Fragment key={conflict.conflict_id}>
                      <tr className="transition hover:bg-slate-50/70">
                        <td className="whitespace-nowrap px-4 py-3">
                          {isError ? (
                            <span className="inline-flex items-center gap-1 rounded-full border border-rose-200 bg-rose-50 px-2.5 py-0.5 font-semibold text-rose-700">
                              <XCircle className="h-3 w-3" />
                              <span>{conflict.severity}</span>
                            </span>
                          ) : (
                            <span className="inline-flex items-center gap-1 rounded-full border border-amber-200 bg-amber-50 px-2.5 py-0.5 font-semibold text-amber-800">
                              <AlertTriangle className="h-3 w-3" />
                              <span>{conflict.severity}</span>
                            </span>
                          )}
                        </td>

                        <td className="whitespace-nowrap px-4 py-3 font-medium text-slate-800 tabular-nums">
                          {conflict.conflict_date}
                        </td>

                        <td className="whitespace-nowrap px-4 py-3 font-medium text-slate-800">
                          {conflict.conflict_type}
                        </td>

                        <td className="px-4 py-3 text-slate-600 tabular-nums">
                          <div className="flex flex-wrap gap-1.5">
                            {conflict.employee_id !== null && (
                              <span className="rounded bg-slate-100 px-1.5 py-0.5">
                                Emp #{conflict.employee_id}
                              </span>
                            )}
                            {conflict.process_id !== null && (
                              <span className="rounded bg-slate-100 px-1.5 py-0.5">
                                Proc #{conflict.process_id}
                              </span>
                            )}
                            {conflict.roster_entry_id !== null && (
                              <span className="rounded bg-slate-100 px-1.5 py-0.5">
                                Entry #{conflict.roster_entry_id}
                              </span>
                            )}
                            {conflict.brand_id !== null && (
                              <span className="rounded bg-slate-100 px-1.5 py-0.5">
                                Brand #{conflict.brand_id}
                              </span>
                            )}
                            {conflict.employee_id === null &&
                              conflict.process_id === null &&
                              conflict.roster_entry_id === null &&
                              conflict.brand_id === null &&
                              '—'}
                          </div>
                        </td>

                        <td className="max-w-md px-4 py-3 text-slate-700">
                          {conflict.description}
                        </td>

                        <td className="whitespace-nowrap px-4 py-3">
                          <span className="rounded-full border border-slate-200 bg-slate-50 px-2 py-0.5 font-medium text-slate-700">
                            {conflict.resolution_status}
                          </span>
                        </td>

                        <td className="whitespace-nowrap px-4 py-3 text-right">
                          <div className="inline-flex items-center gap-1.5">
                            <button
                              type="button"
                              disabled={isExplainingThis}
                              onClick={() =>
                                handleExplainConflict(conflict.conflict_id)
                              }
                              className="inline-flex cursor-pointer items-center gap-1 rounded-md border border-blue-200 bg-blue-50 px-2.5 py-1 font-semibold text-blue-700 transition hover:bg-blue-100 disabled:cursor-not-allowed disabled:opacity-60"
                            >
                              {isExplainingThis ? (
                                <Loader2 className="h-3 w-3 animate-spin" />
                              ) : (
                                <Sparkles className="h-3 w-3" />
                              )}
                              <span>
                                {isExplainingThis ? 'Explaining...' : 'Explain'}
                              </span>
                            </button>

                            <button
                              type="button"
                              onClick={() =>
                                setInspectedConflictId((prev) =>
                                  String(prev) === String(conflict.conflict_id)
                                    ? null
                                    : conflict.conflict_id
                                )
                              }
                              className="inline-flex cursor-pointer items-center gap-1 rounded-md border border-slate-200 bg-white px-2.5 py-1 font-medium text-slate-700 transition hover:bg-slate-50"
                            >
                              <Eye className="h-3 w-3" />
                              <span>{isExpanded ? 'Hide' : 'Inspect'}</span>
                            </button>
                          </div>
                        </td>
                      </tr>

                      {isExpanded ? (
                        <tr className="bg-slate-50/95">
                          <td colSpan={7} className="px-5 py-4">
                            <div className="space-y-3 text-xs">
                              <div className="flex flex-wrap items-center justify-between gap-2">
                                <h4 className="font-semibold text-slate-900">
                                  Conflict Detail — #{conflict.conflict_id} (
                                  {conflict.conflict_type})
                                </h4>
                                <div className="flex items-center gap-3">
                                  {!exp && !isExplainingThis ? (
                                    <button
                                      type="button"
                                      onClick={() =>
                                        handleExplainConflict(
                                          conflict.conflict_id,
                                          { force: true }
                                        )
                                      }
                                      className="inline-flex cursor-pointer items-center gap-1 font-semibold text-indigo-600 hover:underline"
                                    >
                                      <Sparkles className="h-3.5 w-3.5" />
                                      <span>Generate AI Explanation</span>
                                    </button>
                                  ) : null}
                                  <button
                                    type="button"
                                    onClick={() => setInspectedConflictId(null)}
                                    className="cursor-pointer font-semibold text-blue-600 hover:underline"
                                  >
                                    Close Detail
                                  </button>
                                </div>
                              </div>

                              {isExplainingThis ? (
                                <div className="flex items-center gap-2 rounded-xl border border-blue-200 bg-white px-4 py-3 text-slate-600">
                                  <Loader2 className="h-4 w-4 animate-spin text-blue-600" />
                                  <span>
                                    Analyzing leave, availability, holiday, and
                                    backup eligibility facts...
                                  </span>
                                </div>
                              ) : rowExplainError ? (
                                <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-rose-800">
                                  <span>{rowExplainError}</span>
                                  <button
                                    type="button"
                                    onClick={() =>
                                      handleExplainConflict(
                                        conflict.conflict_id,
                                        { force: true }
                                      )
                                    }
                                    className="cursor-pointer rounded-md border border-rose-300 bg-white px-2.5 py-1 text-[11px] font-semibold text-rose-900 hover:bg-rose-100"
                                  >
                                    Retry Explain
                                  </button>
                                </div>
                              ) : exp ? (
                                <div className="space-y-3 rounded-xl border border-blue-200/80 bg-white p-4 shadow-2xs">
                                  <div className="flex flex-wrap items-center justify-between gap-2">
                                    <span className="inline-flex items-center gap-1.5 font-bold text-slate-900">
                                      <Lightbulb className="h-4 w-4 text-amber-500" />
                                      Root-Cause Explanation &amp; Remediation
                                      Advisor
                                    </span>
                                    <span className="rounded-full border border-indigo-200 bg-indigo-50 px-2 py-0.5 text-[10px] font-semibold text-indigo-700 uppercase">
                                      {exp.generation_mode === 'groq' ||
                                      exp.generation_mode === 'gemini'
                                        ? 'AI Advisor'
                                        : 'Smart Diagnostics'}
                                    </span>
                                  </div>

                                  {exp.ai_summary ? (
                                    <div className="rounded-lg border border-indigo-100 bg-indigo-50/50 px-3.5 py-2.5">
                                      <PlainAiNarrative text={exp.ai_summary} />
                                    </div>
                                  ) : null}

                                  {exp.simple_explanation ? (
                                    <div className="grid grid-cols-1 gap-2 rounded-lg border border-sky-200/80 bg-sky-50/50 p-3 text-xs sm:grid-cols-3">
                                      <div>
                                        <span className="block text-[10px] font-bold uppercase tracking-wide text-sky-900">
                                          In Simple Words
                                        </span>
                                        <p className="mt-1 leading-relaxed text-slate-800">
                                          {exp.simple_explanation.what_happened}
                                        </p>
                                      </div>
                                      <div>
                                        <span className="block text-[10px] font-bold uppercase tracking-wide text-amber-900">
                                          Why It Matters
                                        </span>
                                        <p className="mt-1 leading-relaxed text-slate-700">
                                          {exp.simple_explanation.why_it_matters}
                                        </p>
                                      </div>
                                      <div>
                                        <span className="block text-[10px] font-bold uppercase tracking-wide text-emerald-900">
                                          What to Do Next
                                        </span>
                                        <p className="mt-1 leading-relaxed text-slate-800">
                                          {exp.simple_explanation.what_to_do_next}
                                        </p>
                                      </div>
                                    </div>
                                  ) : null}

                                  <p className="leading-relaxed text-slate-800">
                                    {exp.root_cause_explanation}
                                  </p>
                                  <p className="text-slate-600">
                                    {exp.impact_analysis}
                                  </p>

                                  <div>
                                    <p className="text-[11px] font-bold text-slate-700 uppercase">
                                      Recommended Actions
                                    </p>
                                    <ul className="mt-1 list-disc space-y-1 pl-4 text-slate-700">
                                      {(exp.recommended_actions || []).map(
                                        (act, idx) => (
                                          <li key={`${conflict.conflict_id}-act-${idx}`}>
                                            {act}
                                          </li>
                                        )
                                      )}
                                    </ul>
                                  </div>

                                  {(exp.backup_candidates || []).length > 0 ? (
                                    <div>
                                      <div className="flex flex-wrap items-center justify-between gap-2">
                                        <p className="flex items-center gap-1.5 text-[11px] font-bold text-emerald-800 uppercase">
                                          <UserCheck className="h-3.5 w-3.5" />
                                          Ready Eligible Backup Replacements
                                        </p>
                                        <Link
                                          to={`/roster-management?roster_id=${result.roster_id}`}
                                          className="inline-flex items-center gap-1 rounded-md border border-blue-200 bg-blue-50 px-2.5 py-1 text-[11px] font-semibold text-blue-700 transition hover:bg-blue-100"
                                        >
                                          Open Roster Management to Apply Backup
                                        </Link>
                                      </div>
                                      <div className="mt-1.5 flex flex-wrap gap-2">
                                        {exp.backup_candidates.map((bk) => (
                                          <span
                                            key={bk.employee_id}
                                            className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-200 bg-emerald-50 px-2.5 py-1 font-medium text-emerald-900"
                                          >
                                            #{bk.fairness_rank} {bk.full_name} (
                                            {bk.employee_code}) · Score{' '}
                                            {bk.suitability_score}/100
                                          </span>
                                        ))}
                                      </div>
                                    </div>
                                  ) : null}
                                </div>
                              ) : null}

                              <details className="rounded-lg border border-slate-200 bg-white p-2.5">
                                <summary className="cursor-pointer font-medium text-slate-600">
                                  Technical Conflict Record (JSON)
                                </summary>
                                <pre className="mt-2 overflow-x-auto text-slate-800">
                                  {JSON.stringify(conflict, null, 2)}
                                </pre>
                              </details>
                            </div>
                          </td>
                        </tr>
                      ) : null}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Daily Process Staffing Breakdown */}
      {!isMonthly && (
        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
          <h3 className="text-base font-semibold text-slate-900">
            Process Staffing &amp; Shortages ({result.validation_date})
          </h3>
          <p className="mt-0.5 mb-4 text-xs text-slate-500">
            Compares required staff per active operational process against valid
            Working employees scheduled on {result.validation_date}.
          </p>
          <ProcessStaffingRows staffingList={result.process_staffing} />
        </section>
      )}

      {/* Monthly Day-by-Day Breakdown */}
      {isMonthly && (
        <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xs">
          <div className="flex flex-col gap-2 border-b border-slate-200 px-5 py-4 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <h3 className="text-base font-semibold text-slate-900">
                Daily Validation Summary ({dailySummaryRows.length} days)
              </h3>
              <p className="mt-0.5 text-xs text-slate-500">
                Expand any day to inspect process staffing counts and shortages.
              </p>
            </div>

            <button
              type="button"
              onClick={() => setShowOnlyIssueDays((prev) => !prev)}
              className={`cursor-pointer rounded-lg border px-3 py-1.5 text-xs font-semibold transition ${
                showOnlyIssueDays
                  ? 'border-blue-300 bg-blue-50 text-blue-800'
                  : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-50'
              }`}
            >
              {showOnlyIssueDays
                ? 'Showing Issue Days Only'
                : 'Filter Days with Issues / Shortages'}
            </button>
          </div>

          {filteredDailySummary.length === 0 ? (
            <div className="p-8 text-center text-sm text-slate-600">
              No days match the selected issue filter.
            </div>
          ) : (
            <div className="divide-y divide-slate-200">
              {filteredDailySummary.map((day) => {
                const dayStatus = getValidationStatusMeta(day.validation_status);
                const isExpanded = expandedDayDate === day.validation_date;

                return (
                  <div key={day.validation_date} className="bg-white">
                    <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-3 text-xs">
                      <div className="flex flex-wrap items-center gap-3">
                        <span className="font-semibold text-slate-900 tabular-nums">
                          {day.validation_date}
                        </span>
                        <span
                          className={`inline-flex rounded-full border px-2.5 py-0.5 font-semibold ${dayStatus.badge}`}
                        >
                          {day.validation_status}
                        </span>
                        <span className="text-slate-600 tabular-nums">
                          Entries: {day.total_entries} (Valid:{' '}
                          {day.valid_entries}, Invalid: {day.invalid_entries})
                        </span>
                      </div>

                      <div className="flex flex-wrap items-center gap-3 tabular-nums">
                        <span className="font-medium text-rose-700">
                          Errors: {day.error_count}
                        </span>
                        <span className="font-medium text-amber-800">
                          Warnings: {day.warning_count}
                        </span>
                        <button
                          type="button"
                          onClick={() =>
                            setExpandedDayDate((prev) =>
                              prev === day.validation_date
                                ? null
                                : day.validation_date
                            )
                          }
                          className="inline-flex cursor-pointer items-center gap-1 rounded-md border border-slate-200 bg-white px-2.5 py-1 font-semibold text-slate-700 hover:bg-slate-50"
                        >
                          <span>
                            {isExpanded ? 'Hide Staffing' : 'Inspect Staffing'}
                          </span>
                          {isExpanded ? (
                            <ChevronUp className="h-3.5 w-3.5" />
                          ) : (
                            <ChevronDown className="h-3.5 w-3.5" />
                          )}
                        </button>
                      </div>
                    </div>

                    {isExpanded && (
                      <div className="border-t border-slate-100 bg-slate-50 px-5 py-3.5">
                        <ProcessStaffingRows
                          staffingList={day.process_staffing}
                        />
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </section>
      )}
    </div>
  );
}

export default ValidationResultPanel;
