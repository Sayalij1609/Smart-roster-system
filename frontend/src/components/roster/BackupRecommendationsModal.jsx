import { useEffect, useState } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  Loader2,
  Search,
  ShieldAlert,
  UserCheck,
  UserPlus,
  X,
} from 'lucide-react';
import { useMasterListQuery } from '../../hooks/useMasterListQuery';
import { listProcesses } from '../../services/masterDataService';
import {
  createRosterEntry,
  getBackupRecommendations,
  parseRosterApiError,
} from '../../services/rosterService';
import { formatRosterMonthName, getMonthDateBounds } from '../../utils/rosterUtils';

function BackupRecommendationsModal({
  roster,
  initialDate = '',
  initialProcessId = '',
  onAssigned,
  onClose,
}) {
  const periodBounds = getMonthDateBounds(roster.year, roster.month);
  const [targetDate, setTargetDate] = useState(
    initialDate || periodBounds?.min || ''
  );
  const [processId, setProcessId] = useState(
    initialProcessId ? String(initialProcessId) : ''
  );
  const [shiftStart, setShiftStart] = useState('');
  const [shiftEnd, setShiftEnd] = useState('');
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState(null);
  const [result, setResult] = useState(null);
  const [assigningEmpId, setAssigningEmpId] = useState(null);

  const processesQuery = useMasterListQuery(listProcesses, {
    page: 1,
    page_size: 200,
    status: 'Active',
  });

  useEffect(() => {
    const handleKeyDown = (event) => {
      if (event.key === 'Escape' && !assigningEmpId) {
        onClose();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [onClose, assigningEmpId]);

  const handleFindBackups = async (event) => {
    event?.preventDefault?.();
    if (!processId || !targetDate) {
      setErrorMsg('Select both a Process and a Target Date within this roster period.');
      return;
    }
    setErrorMsg(null);
    setLoading(true);
    try {
      const data = await getBackupRecommendations({
        process_id: Number(processId),
        roster_date: targetDate,
        roster_id: roster.roster_id,
        limit: 15,
      });
      setResult(data);
    } catch (err) {
      const parsed = parseRosterApiError(err);
      if (!parsed.isCanceled) {
        setErrorMsg(parsed.message);
      }
    } finally {
      setLoading(false);
    }
  };

  const handleQuickAssign = async (candidate) => {
    if (roster.roster_status !== 'Draft' || assigningEmpId) {
      return;
    }
    setErrorMsg(null);
    setAssigningEmpId(candidate.employee_id);
    try {
      const created = await createRosterEntry({
        roster_id: roster.roster_id,
        employee_id: candidate.employee_id,
        assignment_id: candidate.assignment_id,
        roster_date: targetDate,
        schedule_status: 'Working',
        shift_start: shiftStart || undefined,
        shift_end: shiftEnd || undefined,
        changed_by: 'backup_finder',
      });
      onAssigned?.(created);
    } catch (err) {
      const parsed = parseRosterApiError(err);
      if (!parsed.isCanceled) {
        setErrorMsg(parsed.message);
      }
    } finally {
      setAssigningEmpId(null);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-[1px]"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget && !assigningEmpId) {
          onClose();
        }
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="backup-finder-title"
        className="flex max-h-[90vh] w-full max-w-4xl flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-2xl"
      >
        <div className="flex items-start justify-between gap-3 border-b border-slate-200 bg-gradient-to-r from-blue-50/80 via-sky-50/70 to-white px-6 py-4">
          <div className="flex items-start gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-blue-600 to-sky-600 text-white shadow-xs">
              <UserCheck className="h-5 w-5" />
            </div>
            <div>
              <h2
                id="backup-finder-title"
                className="text-lg font-bold text-slate-900"
              >
                Backup Resource Recommendations
              </h2>
              <p className="mt-0.5 text-xs text-slate-600">
                Find ranked eligible replacement staff by fairness &amp; preference fit for Roster #{roster.roster_id} ({formatRosterMonthName(roster.month)} {roster.year}).
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            disabled={Boolean(assigningEmpId)}
            aria-label="Close modal"
            className="inline-flex h-8 w-8 cursor-pointer items-center justify-center rounded-lg text-slate-500 transition hover:bg-slate-100"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form
          onSubmit={handleFindBackups}
          className="grid grid-cols-1 gap-3 border-b border-slate-200 bg-slate-50/70 px-6 py-4 sm:grid-cols-2 lg:grid-cols-12"
        >
          <div className="lg:col-span-4">
            <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wide text-slate-600">
              Process Queue
            </label>
            <select
              value={processId}
              onChange={(e) => setProcessId(e.target.value)}
              className="h-9 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800 outline-none focus:border-blue-600 focus:ring-2 focus:ring-blue-100"
            >
              <option value="">Select active process...</option>
              {processesQuery.items.map((p) => (
                <option key={p.process_id} value={String(p.process_id)}>
                  {p.process_name} ({p.process_code})
                </option>
              ))}
            </select>
          </div>

          <div className="lg:col-span-3">
            <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wide text-slate-600">
              Date
            </label>
            <input
              type="date"
              min={periodBounds?.min}
              max={periodBounds?.max}
              value={targetDate}
              onChange={(e) => setTargetDate(e.target.value)}
              className="h-9 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800 outline-none focus:border-blue-600 focus:ring-2 focus:ring-blue-100"
            />
          </div>

          <div className="lg:col-span-2">
            <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wide text-slate-600">
              Shift Start
            </label>
            <input
              type="time"
              value={shiftStart}
              onChange={(e) => setShiftStart(e.target.value)}
              className="h-9 w-full rounded-lg border border-slate-200 bg-white px-2.5 text-sm text-slate-800 outline-none focus:border-blue-600 focus:ring-2 focus:ring-blue-100"
            />
          </div>

          <div className="lg:col-span-2">
            <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wide text-slate-600">
              Shift End
            </label>
            <input
              type="time"
              value={shiftEnd}
              onChange={(e) => setShiftEnd(e.target.value)}
              className="h-9 w-full rounded-lg border border-slate-200 bg-white px-2.5 text-sm text-slate-800 outline-none focus:border-blue-600 focus:ring-2 focus:ring-blue-100"
            />
          </div>

          <div className="flex items-end lg:col-span-1">
            <button
              type="submit"
              disabled={loading}
              className="inline-flex h-9 w-full cursor-pointer items-center justify-center gap-1 rounded-lg bg-gradient-to-r from-blue-600 to-indigo-600 px-3 text-xs font-semibold text-white shadow-2xs transition hover:from-blue-700 hover:to-indigo-700 disabled:opacity-60"
            >
              {loading ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Search className="h-4 w-4" />
              )}
              <span className="sm:hidden lg:hidden">Find</span>
            </button>
          </div>
        </form>

        <div className="flex-1 space-y-5 overflow-y-auto px-6 py-5">
          {errorMsg ? (
            <div
              role="alert"
              className="flex items-start gap-2.5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800"
            >
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
              <p>{errorMsg}</p>
            </div>
          ) : null}

          {!result && !loading ? (
            <div className="rounded-xl border border-dashed border-slate-300 bg-slate-50/50 p-10 text-center text-sm text-slate-600">
              Select a Process Queue and Target Date above, then click Search to inspect ranked eligible backup staff and secondary cross-trained candidates.
            </div>
          ) : null}

          {result ? (
            <>
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-blue-200 bg-blue-50/60 px-4 py-3 text-xs text-blue-950">
                <div>
                  <span className="font-bold">{result.process_name}</span> on{' '}
                  <span className="font-mono font-semibold">{result.roster_date}</span>{' '}
                  • Required Staff:{' '}
                  <strong className="tabular-nums">{result.required_staff}</strong> •{' '}
                  Operational:{' '}
                  <strong>{result.process_operational ? 'Yes' : 'Closed'}</strong>
                </div>
                <span className="rounded-full border border-blue-200 bg-white px-2.5 py-0.5 font-semibold text-blue-700 tabular-nums">
                  {result.eligible_backup_count} Direct Backups
                </span>
              </div>

              <div>
                <h3 className="text-xs font-bold uppercase tracking-wide text-slate-600">
                  Ranked Primary Backup Candidates ({result.eligible_backups.length})
                </h3>
                {result.eligible_backups.length === 0 ? (
                  <p className="mt-2 rounded-lg border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs text-amber-800">
                    No direct assigned employees are available on this date. Check cross-process secondary candidates below.
                  </p>
                ) : (
                  <div className="mt-2.5 space-y-2">
                    {result.eligible_backups.map((cand) => (
                      <div
                        key={cand.employee_id}
                        className="flex flex-col justify-between gap-3 rounded-xl border border-slate-200 bg-white p-3.5 shadow-2xs sm:flex-row sm:items-center"
                      >
                        <div>
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="inline-flex h-5 w-5 items-center justify-center rounded-full bg-blue-600 text-[11px] font-bold text-white">
                              #{cand.fairness_rank}
                            </span>
                            <span className="font-semibold text-slate-900">
                              {cand.full_name}
                            </span>
                            <span className="font-mono text-xs text-blue-600">
                              {cand.employee_code}
                            </span>
                            <span className="inline-flex items-center gap-1 rounded-full border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-[11px] font-semibold text-emerald-700">
                              <CheckCircle2 className="h-3 w-3" />
                              Score {cand.suitability_score}/100
                            </span>
                          </div>
                          <div className="mt-1.5 flex flex-wrap gap-1.5">
                            {cand.match_reasons.map((reason) => (
                              <span
                                key={reason}
                                className="rounded-md bg-slate-100 px-2 py-0.5 text-[11px] text-slate-600"
                              >
                                {reason}
                              </span>
                            ))}
                          </div>
                        </div>

                        {roster.roster_status === 'Draft' ? (
                          <button
                            type="button"
                            onClick={() => handleQuickAssign(cand)}
                            disabled={Boolean(assigningEmpId)}
                            className="inline-flex h-8 shrink-0 cursor-pointer items-center gap-1.5 rounded-lg bg-gradient-to-r from-blue-600 to-teal-600 px-3 text-xs font-semibold text-white shadow-2xs transition hover:from-blue-700 hover:to-teal-700 disabled:opacity-60"
                          >
                            {assigningEmpId === cand.employee_id ? (
                              <Loader2 className="h-3.5 w-3.5 animate-spin" />
                            ) : (
                              <UserPlus className="h-3.5 w-3.5" />
                            )}
                            <span>Assign to Draft</span>
                          </button>
                        ) : null}
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {result.secondary_candidates.length > 0 ? (
                <div>
                  <h3 className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-slate-600">
                    <ShieldAlert className="h-3.5 w-3.5 text-amber-600" />
                    Secondary / Cross-Process Free Candidates ({result.secondary_candidates.length})
                  </h3>
                  <div className="mt-2 space-y-2">
                    {result.secondary_candidates.map((sec) => (
                      <div
                        key={sec.employee_id}
                        className="rounded-xl border border-amber-200/80 bg-amber-50/40 px-4 py-3 text-xs"
                      >
                        <div className="flex flex-wrap items-center gap-2 font-semibold text-slate-900">
                          <span>{sec.full_name}</span>
                          <span className="font-mono text-blue-700">{sec.employee_code}</span>
                          {sec.same_brand ? (
                            <span className="rounded-full border border-sky-200 bg-sky-50 px-2 py-0.5 text-[10px] font-semibold text-sky-700">
                              Same Brand
                            </span>
                          ) : null}
                        </div>
                        <p className="mt-1 text-slate-600">{sec.blocking_note}</p>
                      </div>
                    ))}
                  </div>
                </div>
              ) : null}
            </>
          ) : null}
        </div>
      </div>
    </div>
  );
}

export default BackupRecommendationsModal;
