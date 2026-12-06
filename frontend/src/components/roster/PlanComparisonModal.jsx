import { useEffect, useState } from 'react';
import {
  AlertCircle,
  ArrowLeftRight,
  BarChart3,
  Loader2,
  Sparkles,
  X,
} from 'lucide-react';
import {
  compareAllocationStrategies,
  compareRosters,
  parseRosterApiError,
} from '../../services/rosterService';
import { formatRosterMonthName } from '../../utils/rosterUtils';

function DeltaBadge({ value, invertGood = false, suffix = '' }) {
  const num = Number(value ?? 0);
  if (num === 0) {
    return (
      <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] text-slate-600">
        0{suffix}
      </span>
    );
  }
  const positiveGood = invertGood ? num < 0 : num > 0;
  return (
    <span
      className={`rounded border px-1.5 py-0.5 font-mono text-[11px] font-semibold ${
        positiveGood
          ? 'border-emerald-200 bg-emerald-50 text-emerald-700'
          : 'border-amber-200 bg-amber-50 text-amber-800'
      }`}
    >
      {num > 0 ? `+${num}` : num}
      {suffix}
    </span>
  );
}

function PlanComparisonModal({
  rosters,
  currentRosterId,
  canApplyStrategy = false,
  onSelectStrategy = null,
  onClose,
}) {
  const [activeTab, setActiveTab] = useState('saved');
  const [leftId, setLeftId] = useState(() =>
    currentRosterId ? String(currentRosterId) : rosters[0]?.roster_id ? String(rosters[0].roster_id) : ''
  );
  const [rightId, setRightId] = useState(() => {
    const other = rosters.find((r) => String(r.roster_id) !== String(currentRosterId));
    return other ? String(other.roster_id) : '';
  });
  const [strategyRosterId, setStrategyRosterId] = useState(() =>
    currentRosterId ? String(currentRosterId) : rosters[0]?.roster_id ? String(rosters[0].roster_id) : ''
  );

  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState(null);
  const [savedResult, setSavedResult] = useState(null);
  const [strategyResult, setStrategyResult] = useState(null);

  useEffect(() => {
    const handleKeyDown = (event) => {
      if (event.key === 'Escape') {
        onClose();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [onClose]);

  const handleRunSavedCompare = async () => {
    if (!leftId || !rightId || leftId === rightId) {
      setErrorMsg('Please select two different saved rosters to compare.');
      return;
    }
    setErrorMsg(null);
    setLoading(true);
    try {
      const data = await compareRosters(leftId, rightId);
      setSavedResult(data);
    } catch (err) {
      const parsed = parseRosterApiError(err);
      if (!parsed.isCanceled) {
        setErrorMsg(parsed.message);
      }
    } finally {
      setLoading(false);
    }
  };

  const handleRunStrategyCompare = async () => {
    if (!strategyRosterId) {
      setErrorMsg('Please select a target roster to simulate strategies for.');
      return;
    }
    setErrorMsg(null);
    setLoading(true);
    try {
      const data = await compareAllocationStrategies({
        roster_id: Number(strategyRosterId),
      });
      setStrategyResult(data);
    } catch (err) {
      const parsed = parseRosterApiError(err);
      if (!parsed.isCanceled) {
        setErrorMsg(parsed.message);
      }
    } finally {
      setLoading(false);
    }
  };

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
        aria-labelledby="plan-comparison-title"
        className="flex max-h-[92vh] w-full max-w-5xl flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-2xl"
      >
        <div className="flex items-start justify-between gap-3 border-b border-slate-200 bg-gradient-to-r from-indigo-50/80 via-blue-50/70 to-white px-6 py-4">
          <div className="flex items-start gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-600 to-blue-600 text-white shadow-xs">
              <ArrowLeftRight className="h-5 w-5" />
            </div>
            <div>
              <h2 id="plan-comparison-title" className="text-lg font-bold text-slate-900">
                Compare Alternative Roster Plans
              </h2>
              <p className="mt-0.5 text-xs text-slate-600">
                Compare two saved roster versions side-by-side or simulate alternative fairness &amp; rotating weekly-off strategies in memory.
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label="Close comparison dialog"
            className="inline-flex h-8 w-8 cursor-pointer items-center justify-center rounded-lg text-slate-500 transition hover:bg-slate-100"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 bg-slate-50/70 px-6 py-3">
          <div className="flex gap-1.5 rounded-xl border border-slate-200 bg-white p-1">
            <button
              type="button"
              onClick={() => {
                setErrorMsg(null);
                setActiveTab('saved');
              }}
              className={`inline-flex cursor-pointer items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                activeTab === 'saved'
                  ? 'bg-gradient-to-r from-blue-600 to-indigo-600 text-white'
                  : 'text-slate-600 hover:bg-slate-50'
              }`}
            >
              <BarChart3 className="h-3.5 w-3.5" />
              Compare Saved Versions
            </button>
            <button
              type="button"
              onClick={() => {
                setErrorMsg(null);
                setActiveTab('strategies');
              }}
              className={`inline-flex cursor-pointer items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                activeTab === 'strategies'
                  ? 'bg-gradient-to-r from-blue-600 to-indigo-600 text-white'
                  : 'text-slate-600 hover:bg-slate-50'
              }`}
            >
              <Sparkles className="h-3.5 w-3.5" />
              Simulate Alternative Strategies
            </button>
          </div>
        </div>

        <div className="flex-1 space-y-5 overflow-y-auto px-6 py-5">
          {activeTab === 'saved' ? (
            <div className="grid grid-cols-1 gap-3 rounded-xl border border-slate-200 bg-slate-50/70 p-4 sm:grid-cols-12">
              <div className="sm:col-span-5">
                <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wide text-slate-600">
                  Plan A (Baseline)
                </label>
                <select
                  value={leftId}
                  onChange={(e) => setLeftId(e.target.value)}
                  className="h-9 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800 outline-none focus:border-blue-600"
                >
                  <option value="">Select roster...</option>
                  {rosters.map((r) => (
                    <option key={r.roster_id} value={String(r.roster_id)}>
                      #{r.roster_id} — {formatRosterMonthName(r.month)} {r.year} v{r.version} ({r.roster_status})
                    </option>
                  ))}
                </select>
              </div>

              <div className="sm:col-span-5">
                <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wide text-slate-600">
                  Plan B (Comparison)
                </label>
                <select
                  value={rightId}
                  onChange={(e) => setRightId(e.target.value)}
                  className="h-9 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800 outline-none focus:border-blue-600"
                >
                  <option value="">Select roster...</option>
                  {rosters.map((r) => (
                    <option key={r.roster_id} value={String(r.roster_id)}>
                      #{r.roster_id} — {formatRosterMonthName(r.month)} {r.year} v{r.version} ({r.roster_status})
                    </option>
                  ))}
                </select>
              </div>

              <div className="flex items-end sm:col-span-2">
                <button
                  type="button"
                  onClick={handleRunSavedCompare}
                  disabled={loading}
                  className="inline-flex h-9 w-full cursor-pointer items-center justify-center gap-1.5 rounded-lg bg-gradient-to-r from-blue-600 to-indigo-600 px-3 text-xs font-semibold text-white transition hover:from-blue-700 hover:to-indigo-700 disabled:opacity-60"
                >
                  {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : 'Compare'}
                </button>
              </div>
            </div>
          ) : (
            <div className="grid grid-cols-1 gap-3 rounded-xl border border-slate-200 bg-slate-50/70 p-4 sm:grid-cols-12">
              <div className="sm:col-span-9">
                <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wide text-slate-600">
                  Target Period Roster
                </label>
                <select
                  value={strategyRosterId}
                  onChange={(e) => setStrategyRosterId(e.target.value)}
                  className="h-9 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800 outline-none focus:border-blue-600"
                >
                  <option value="">Select roster...</option>
                  {rosters.map((r) => (
                    <option key={r.roster_id} value={String(r.roster_id)}>
                      #{r.roster_id} — {formatRosterMonthName(r.month)} {r.year} v{r.version} ({r.roster_status})
                    </option>
                  ))}
                </select>
              </div>
              <div className="flex items-end sm:col-span-3">
                <button
                  type="button"
                  onClick={handleRunStrategyCompare}
                  disabled={loading}
                  className="inline-flex h-9 w-full cursor-pointer items-center justify-center gap-1.5 rounded-lg bg-gradient-to-r from-blue-600 to-indigo-600 px-3 text-xs font-semibold text-white transition hover:from-blue-700 hover:to-indigo-700 disabled:opacity-60"
                >
                  {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : 'Run 3-Way Simulation'}
                </button>
              </div>
            </div>
          )}

          {errorMsg ? (
            <div
              role="alert"
              className="flex items-start gap-2.5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800"
            >
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
              <p>{errorMsg}</p>
            </div>
          ) : null}

          {activeTab === 'saved' && savedResult ? (
            <div className="space-y-5">
              <div className="overflow-x-auto rounded-xl border border-slate-200">
                <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
                  <thead className="bg-slate-50 font-semibold uppercase tracking-wide text-slate-500">
                    <tr>
                      <th className="px-4 py-3">Metric</th>
                      <th className="px-4 py-3">Plan A (#{savedResult.left_roster.roster_id})</th>
                      <th className="px-4 py-3">Plan B (#{savedResult.right_roster.roster_id})</th>
                      <th className="px-4 py-3">Delta (B − A)</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 bg-white tabular-nums">
                    <tr>
                      <td className="px-4 py-2.5 font-medium text-slate-700">Coverage %</td>
                      <td className="px-4 py-2.5">{savedResult.left_roster.coverage_pct}%</td>
                      <td className="px-4 py-2.5">{savedResult.right_roster.coverage_pct}%</td>
                      <td className="px-4 py-2.5">
                        <DeltaBadge value={savedResult.deltas.coverage_pct_delta} suffix="%" />
                      </td>
                    </tr>
                    <tr>
                      <td className="px-4 py-2.5 font-medium text-slate-700">Assigned / Shortage</td>
                      <td className="px-4 py-2.5">
                        {savedResult.left_roster.total_assigned_staff} / {savedResult.left_roster.total_shortage} short
                      </td>
                      <td className="px-4 py-2.5">
                        {savedResult.right_roster.total_assigned_staff} / {savedResult.right_roster.total_shortage} short
                      </td>
                      <td className="px-4 py-2.5">
                        <DeltaBadge value={savedResult.deltas.shortage_delta} invertGood suffix=" short" />
                      </td>
                    </tr>
                    <tr>
                      <td className="px-4 py-2.5 font-medium text-slate-700">Workload Spread (Max−Min)</td>
                      <td className="px-4 py-2.5">
                        {savedResult.left_roster.workload_spread} days (σ={savedResult.left_roster.workload_stddev})
                      </td>
                      <td className="px-4 py-2.5">
                        {savedResult.right_roster.workload_spread} days (σ={savedResult.right_roster.workload_stddev})
                      </td>
                      <td className="px-4 py-2.5">
                        <DeltaBadge value={savedResult.deltas.workload_spread_delta} invertGood suffix="d" />
                      </td>
                    </tr>
                    <tr>
                      <td className="px-4 py-2.5 font-medium text-slate-700">Weekend Shifts</td>
                      <td className="px-4 py-2.5">{savedResult.left_roster.weekend_working_shifts}</td>
                      <td className="px-4 py-2.5">{savedResult.right_roster.weekend_working_shifts}</td>
                      <td className="px-4 py-2.5">
                        <DeltaBadge value={savedResult.deltas.weekend_shifts_delta} />
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>

              {savedResult.slot_differences.length > 0 ? (
                <div>
                  <h4 className="text-xs font-bold uppercase tracking-wide text-slate-600">
                    Slot Assignment Diffs ({savedResult.changed_slots_count} total changes)
                  </h4>
                  <div className="mt-2 max-h-56 overflow-y-auto rounded-xl border border-slate-200">
                    <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
                      <thead className="bg-slate-50 font-semibold text-slate-500 uppercase">
                        <tr>
                          <th className="px-3 py-2">Date</th>
                          <th className="px-3 py-2">Process</th>
                          <th className="px-3 py-2">Plan A Staff</th>
                          <th className="px-3 py-2">Plan B Staff</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100 bg-white">
                        {savedResult.slot_differences.map((diff) => (
                          <tr key={`${diff.date}-${diff.process_id}`}>
                            <td className="px-3 py-2 font-mono">{diff.date}</td>
                            <td className="px-3 py-2 font-medium text-slate-800">{diff.process_name}</td>
                            <td className="px-3 py-2 text-slate-600">
                              {diff.left_employees.join(', ') || 'Unassigned'}
                            </td>
                            <td className="px-3 py-2 font-medium text-blue-700">
                              {diff.right_employees.join(', ') || 'Unassigned'}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              ) : null}
            </div>
          ) : null}

          {activeTab === 'strategies' && strategyResult ? (
            <div className="space-y-5">
              <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
                {strategyResult.strategies.map((strat) => (
                  <div
                    key={strat.strategy_key}
                    className="rounded-xl border border-slate-200 bg-gradient-to-b from-white to-slate-50/70 p-4 shadow-2xs"
                  >
                    <p className="text-sm font-bold text-slate-900">
                      {strat.strategy_label}
                    </p>
                    <dl className="mt-3 space-y-1.5 text-xs tabular-nums">
                      <div className="flex justify-between">
                        <dt className="text-slate-500">Coverage</dt>
                        <dd className="font-semibold text-emerald-700">{strat.coverage_pct}%</dd>
                      </div>
                      <div className="flex justify-between">
                        <dt className="text-slate-500">Assigned / Short</dt>
                        <dd className="font-semibold text-slate-800">
                          {strat.total_assigned_staff} / {strat.total_shortage}
                        </dd>
                      </div>
                      <div className="flex justify-between">
                        <dt className="text-slate-500">Shift Spread (Min–Max)</dt>
                        <dd className="font-semibold text-blue-700">
                          {strat.min_working_days}–{strat.max_working_days} (σ={strat.workload_stddev})
                        </dd>
                      </div>
                      <div className="flex justify-between">
                        <dt className="text-slate-500">Weekend Shift Spread</dt>
                        <dd className="font-semibold text-indigo-700">{strat.weekend_shift_spread}d</dd>
                      </div>
                      <div className="flex justify-between">
                        <dt className="text-slate-500">Preference Fit</dt>
                        <dd className="font-semibold text-teal-700">{strat.preference_fit_pct}%</dd>
                      </div>
                      <div className="flex justify-between">
                        <dt className="text-slate-500">Diff Slots vs Baseline</dt>
                        <dd className="font-mono text-slate-700">{strat.diff_slots_vs_baseline}</dd>
                      </div>
                    </dl>
                    {onSelectStrategy ? (
                      <button
                        type="button"
                        onClick={() => onSelectStrategy(strat.strategy_key)}
                        disabled={!canApplyStrategy}
                        title={
                          canApplyStrategy
                            ? 'Open Auto-Generator pre-configured with this strategy'
                            : 'Select an empty Draft roster first to auto-generate with this strategy'
                        }
                        className="mt-3 inline-flex h-8 w-full cursor-pointer items-center justify-center gap-1.5 rounded-lg border border-blue-200 bg-white px-3 text-xs font-semibold text-blue-700 transition hover:bg-blue-50 disabled:cursor-not-allowed disabled:opacity-50"
                      >
                        <Sparkles className="h-3.5 w-3.5 text-blue-600" />
                        <span>
                          {canApplyStrategy
                            ? 'Use Strategy in Auto-Generator'
                            : 'Load Empty Draft to Apply'}
                        </span>
                      </button>
                    ) : null}
                  </div>
                ))}
              </div>

              <div className="max-h-60 overflow-y-auto rounded-xl border border-slate-200">
                <table className="min-w-full divide-y divide-slate-200 text-left text-xs tabular-nums">
                  <thead className="bg-slate-50 font-semibold text-slate-500 uppercase">
                    <tr>
                      <th className="px-3 py-2.5">Employee</th>
                      <th className="px-3 py-2.5">Baseline Days (Wknd)</th>
                      <th className="px-3 py-2.5">Rotating Offs Days (Wknd)</th>
                      <th className="px-3 py-2.5">Pref-Weighted Days (Wknd)</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 bg-white">
                    {strategyResult.employee_breakdown.map((row) => (
                      <tr key={row.employee_id}>
                        <td className="px-3 py-2 font-medium text-slate-900">{row.employee_name}</td>
                        <td className="px-3 py-2">{row.baseline_days} ({row.baseline_weekends})</td>
                        <td className="px-3 py-2 text-blue-700">{row.rotating_days} ({row.rotating_weekends})</td>
                        <td className="px-3 py-2 text-teal-700">{row.preference_days} ({row.preference_weekends})</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
}

export default PlanComparisonModal;
