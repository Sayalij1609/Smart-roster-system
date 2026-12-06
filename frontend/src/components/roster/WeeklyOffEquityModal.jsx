import { useEffect, useState } from 'react';
import { AlertCircle, CheckCircle2, Loader2, Scale, X } from 'lucide-react';
import { useMasterListQuery } from '../../hooks/useMasterListQuery';
import { listProcesses } from '../../services/masterDataService';
import {
  getWeeklyOffEquity,
  parseRosterApiError,
} from '../../services/rosterService';
import { formatRosterMonthName } from '../../utils/rosterUtils';

function WeeklyOffEquityModal({ roster, onClose }) {
  const [processId, setProcessId] = useState('');
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState(null);

  const processesQuery = useMasterListQuery(listProcesses, {
    page: 1,
    page_size: 200,
  });

  useEffect(() => {
    const handleKey = (e) => {
      if (e.key === 'Escape') {
        onClose();
      }
    };
    window.addEventListener('keydown', handleKey);
    return () => window.removeEventListener('keydown', handleKey);
  }, [onClose]);

  useEffect(() => {
    let ignore = false;
    const controller = new AbortController();
    const trimmedProcessId = String(processId ?? '').trim();
    const queryParams = trimmedProcessId ? { process_id: Number(trimmedProcessId) } : {};
    getWeeklyOffEquity(roster.roster_id, queryParams, { signal: controller.signal })
      .then((res) => {
        if (!ignore) {
          setData(res);
          setErrorMsg(null);
          setLoading(false);
        }
      })
      .catch((err) => {
        if (!ignore) {
          const parsed = parseRosterApiError(err);
          if (!parsed.isCanceled) {
            setErrorMsg(parsed.message);
            setLoading(false);
          }
        }
      });
    return () => {
      ignore = true;
      controller.abort();
    };
  }, [roster.roster_id, processId]);

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-[1px]"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) {
          onClose();
        }
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="equity-modal-title"
        className="flex max-h-[90vh] w-full max-w-4xl flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-2xl"
      >
        <div className="flex items-start justify-between gap-3 border-b border-slate-200 bg-gradient-to-r from-teal-50/80 via-sky-50/70 to-white px-6 py-4">
          <div className="flex items-start gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-teal-600 to-blue-600 text-white shadow-xs">
              <Scale className="h-5 w-5" />
            </div>
            <div>
              <h2 id="equity-modal-title" className="text-lg font-bold text-slate-900">
                Weekly Off &amp; Weekend Equity Report
              </h2>
              <p className="mt-0.5 text-xs text-slate-600">
                Roster #{roster.roster_id} · {formatRosterMonthName(roster.month)} {roster.year} v{roster.version} ({roster.roster_status})
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label="Close modal"
            className="inline-flex h-8 w-8 cursor-pointer items-center justify-center rounded-lg text-slate-500 hover:bg-slate-100"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex items-center justify-between gap-3 border-b border-slate-200 bg-slate-50/70 px-6 py-3">
          <label className="text-xs font-semibold text-slate-600 uppercase">
            Filter Queue
          </label>
          <select
            value={processId}
            onChange={(e) => {
              setLoading(true);
              setProcessId(e.target.value);
            }}
            className="h-8 rounded-lg border border-slate-200 bg-white px-3 text-xs font-medium text-slate-800 outline-none focus:border-blue-600"
          >
            <option value="">All Processes in Roster</option>
            {processesQuery.items.map((p) => (
              <option key={p.process_id} value={String(p.process_id)}>
                {p.process_name} ({p.process_code})
              </option>
            ))}
          </select>
        </div>

        <div className="flex-1 space-y-4 overflow-y-auto px-6 py-5">
          {loading ? (
            <div className="flex items-center justify-center gap-2 py-10 text-sm text-slate-600">
              <Loader2 className="h-5 w-5 animate-spin text-blue-600" />
              <span>Analyzing rest days and weekend shift balance...</span>
            </div>
          ) : errorMsg ? (
            <div
              role="alert"
              className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-800"
            >
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
              <p>{errorMsg}</p>
            </div>
          ) : data ? (
            <>
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                <div className="rounded-xl border border-slate-200 bg-slate-50 p-3.5">
                  <p className="text-[11px] font-semibold text-slate-500 uppercase">
                    Equity Score
                  </p>
                  <p className="mt-1 flex items-center gap-1.5 text-xl font-bold text-blue-700 tabular-nums">
                    {data.equity_score}/100
                    <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                  </p>
                </div>
                <div className="rounded-xl border border-slate-200 bg-slate-50 p-3.5">
                  <p className="text-[11px] font-semibold text-slate-500 uppercase">
                    Rest Day Spread
                  </p>
                  <p className="mt-1 text-xl font-bold text-slate-900 tabular-nums">
                    {data.rest_day_spread}d
                  </p>
                </div>
                <div className="rounded-xl border border-slate-200 bg-slate-50 p-3.5">
                  <p className="text-[11px] font-semibold text-slate-500 uppercase">
                    Weekend Off Spread
                  </p>
                  <p className="mt-1 text-xl font-bold text-indigo-700 tabular-nums">
                    {data.weekend_off_spread}d
                  </p>
                </div>
                <div className="rounded-xl border border-slate-200 bg-slate-50 p-3.5">
                  <p className="text-[11px] font-semibold text-slate-500 uppercase">
                    Max Team Streak
                  </p>
                  <p className="mt-1 text-xl font-bold text-teal-700 tabular-nums">
                    {data.max_team_consecutive_days}d
                  </p>
                </div>
              </div>

              <div className="overflow-x-auto rounded-xl border border-slate-200">
                <table className="min-w-full divide-y divide-slate-200 text-left text-xs tabular-nums">
                  <thead className="bg-slate-50 font-semibold text-slate-500 uppercase">
                    <tr>
                      <th className="px-4 py-2.5">Employee</th>
                      <th className="px-3 py-2.5 text-right">Working Days</th>
                      <th className="px-3 py-2.5 text-right">Total Rest Days</th>
                      <th className="px-3 py-2.5 text-right">Weekend Shifts</th>
                      <th className="px-3 py-2.5 text-right">Weekend Offs</th>
                      <th className="px-4 py-2.5 text-right">Max Streak</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 bg-white">
                    {data.employees.map((emp) => (
                      <tr key={emp.employee_id}>
                        <td className="px-4 py-2 font-medium text-slate-900">
                          {emp.employee_name}{' '}
                          <span className="font-mono text-slate-400">({emp.employee_code})</span>
                        </td>
                        <td className="px-3 py-2 text-right font-semibold text-slate-800">
                          {emp.working_days}
                        </td>
                        <td className="px-3 py-2 text-right font-semibold text-emerald-700">
                          {emp.total_rest_days}
                        </td>
                        <td className="px-3 py-2 text-right text-slate-700">
                          {emp.weekend_working_days}
                        </td>
                        <td className="px-3 py-2 text-right font-semibold text-indigo-700">
                          {emp.weekend_off_days}
                        </td>
                        <td className="px-4 py-2 text-right text-slate-700">
                          {emp.max_consecutive_working_days}d
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          ) : null}
        </div>
      </div>
    </div>
  );
}

export default WeeklyOffEquityModal;
