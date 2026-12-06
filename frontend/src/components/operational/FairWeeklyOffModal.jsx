import { useState } from 'react';
import { AlertCircle, CheckCircle2, Loader2, Scale } from 'lucide-react';
import { useMasterListQuery } from '../../hooks/useMasterListQuery';
import { listPods, listProcesses } from '../../services/masterDataService';
import {
  balanceTeamWeeklyOffs,
  parseRosterApiError,
} from '../../services/rosterService';
import MasterModalShell from '../master/MasterModalShell';

function FairWeeklyOffModal({ onClose, onApplied }) {
  const [effectiveFrom, setEffectiveFrom] = useState('2027-01-01');
  const [podId, setPodId] = useState('');
  const [processId, setProcessId] = useState('');
  const [offsPerWeek, setOffsPerWeek] = useState(1);
  const [previewData, setPreviewData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [applying, setApplying] = useState(false);
  const [errorMsg, setErrorMsg] = useState(null);

  const podsQuery = useMasterListQuery(listPods, { page: 1, page_size: 200 });
  const processesQuery = useMasterListQuery(listProcesses, { page: 1, page_size: 200, status: 'Active' });

  const buildPayload = (apply) => ({
    effective_from: effectiveFrom,
    pod_id: podId ? Number(podId) : null,
    process_id: processId ? Number(processId) : null,
    weekly_offs_per_week: Number(offsPerWeek),
    apply,
  });

  const handlePreview = async () => {
    if (!effectiveFrom) {
      setErrorMsg('Effective From date is required.');
      return;
    }
    setErrorMsg(null);
    setLoading(true);
    try {
      const res = await balanceTeamWeeklyOffs(buildPayload(false));
      setPreviewData(res);
    } catch (err) {
      const parsed = parseRosterApiError(err);
      if (!parsed.isCanceled) {
        setErrorMsg(parsed.message);
      }
    } finally {
      setLoading(false);
    }
  };

  const handleApply = async () => {
    if (!effectiveFrom || applying) {
      return;
    }
    setErrorMsg(null);
    setApplying(true);
    try {
      const res = await balanceTeamWeeklyOffs(buildPayload(true));
      onApplied?.(res);
    } catch (err) {
      const parsed = parseRosterApiError(err);
      if (!parsed.isCanceled) {
        setErrorMsg(parsed.message);
      }
    } finally {
      setApplying(false);
    }
  };

  return (
    <MasterModalShell
      title="Fair Distribution of Weekly Offs"
      subtitle="Distribute rotating Weekly Off days round-robin across Sunday–Saturday so coverage stays balanced."
      icon={Scale}
      busy={applying}
      maxWidthClass="max-w-3xl"
      onClose={onClose}
      footer={
        <div className="flex w-full flex-wrap items-center justify-between gap-2.5">
          <button
            type="button"
            onClick={handlePreview}
            disabled={loading || applying}
            className="inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-lg border border-blue-200 bg-blue-50 px-3.5 text-xs font-semibold text-blue-700 transition hover:bg-blue-100 disabled:opacity-60"
          >
            {loading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : null}
            <span>Preview Distribution</span>
          </button>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onClose}
              disabled={applying}
              className="inline-flex h-9 cursor-pointer items-center rounded-lg border border-slate-200 bg-white px-4 text-sm font-medium text-slate-700 transition hover:bg-slate-50"
            >
              Cancel
            </button>
            <button
              type="button"
              onClick={handleApply}
              disabled={!previewData || applying}
              className="inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-xl bg-gradient-to-r from-blue-600 to-teal-600 px-4 text-sm font-semibold text-white shadow-xs transition hover:from-blue-700 hover:to-teal-700 disabled:opacity-55"
            >
              {applying ? <Loader2 className="h-4 w-4 animate-spin" /> : <CheckCircle2 className="h-4 w-4" />}
              <span>Apply Balanced Weekly Offs</span>
            </button>
          </div>
        </div>
      }
    >
      <div className="space-y-4">
        <div className="grid grid-cols-1 gap-3 rounded-xl border border-slate-200 bg-slate-50/70 p-4 sm:grid-cols-2 lg:grid-cols-4">
          <div>
            <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wide text-slate-600">
              Effective From
            </label>
            <input
              type="date"
              value={effectiveFrom}
              onChange={(e) => setEffectiveFrom(e.target.value)}
              className="h-9 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800 outline-none focus:border-blue-600"
            />
          </div>

          <div>
            <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wide text-slate-600">
              Filter Pod
            </label>
            <select
              value={podId}
              onChange={(e) => setPodId(e.target.value)}
              className="h-9 w-full rounded-lg border border-slate-200 bg-white px-2.5 text-sm text-slate-800 outline-none focus:border-blue-600"
            >
              <option value="">All Active Pods</option>
              {podsQuery.items.map((p) => (
                <option key={p.pod_id} value={String(p.pod_id)}>
                  {p.pod_name}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wide text-slate-600">
              Filter Process
            </label>
            <select
              value={processId}
              onChange={(e) => setProcessId(e.target.value)}
              className="h-9 w-full rounded-lg border border-slate-200 bg-white px-2.5 text-sm text-slate-800 outline-none focus:border-blue-600"
            >
              <option value="">All Processes</option>
              {processesQuery.items.map((pr) => (
                <option key={pr.process_id} value={String(pr.process_id)}>
                  {pr.process_name}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wide text-slate-600">
              Weekly Offs / Employee
            </label>
            <select
              value={String(offsPerWeek)}
              onChange={(e) => setOffsPerWeek(Number(e.target.value))}
              className="h-9 w-full rounded-lg border border-slate-200 bg-white px-2.5 text-sm text-slate-800 outline-none focus:border-blue-600"
            >
              <option value="1">1 Day / Week</option>
              <option value="2">2 Consecutive Days / Week</option>
            </select>
          </div>
        </div>

        {errorMsg ? (
          <div
            role="alert"
            className="flex items-start gap-2.5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800"
          >
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
            <p>{errorMsg}</p>
          </div>
        ) : null}

        {previewData ? (
          <div className="space-y-4">
            <div className="grid grid-cols-7 gap-1.5">
              {previewData.daily_available_coverage.map((day) => (
                <div
                  key={day.day_of_week}
                  className="rounded-lg border border-slate-200 bg-white p-2 text-center text-xs"
                >
                  <p className="font-bold text-slate-700">{day.day_name.slice(0, 3)}</p>
                  <p className="mt-1 font-semibold text-emerald-700 tabular-nums">
                    {day.available_employees} Avail
                  </p>
                  <p className="text-[11px] text-indigo-600 tabular-nums">
                    {day.weekly_off_employees} Off
                  </p>
                </div>
              ))}
            </div>

            <div className="max-h-56 overflow-y-auto rounded-xl border border-slate-200">
              <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
                <thead className="bg-slate-50 font-semibold text-slate-500 uppercase">
                  <tr>
                    <th className="px-4 py-2.5">Employee</th>
                    <th className="px-4 py-2.5">Assigned Weekly Off Day(s)</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 bg-white">
                  {previewData.employee_plans.map((emp) => (
                    <tr key={emp.employee_id}>
                      <td className="px-4 py-2 font-medium text-slate-900">
                        {emp.employee_name}{' '}
                        <span className="font-mono text-slate-400">({emp.employee_code})</span>
                      </td>
                      <td className="px-4 py-2 font-semibold text-indigo-700">
                        {emp.off_day_names.join(', ')}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        ) : null}
      </div>
    </MasterModalShell>
  );
}

export default FairWeeklyOffModal;
