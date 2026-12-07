import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertCircle,
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ListChecks,
  Loader2,
  Sparkles,
  X,
} from 'lucide-react';
import PlainAiNarrative from '../common/PlainAiNarrative';
import {
  getRosterAiAnalysis,
  parseRosterApiError,
} from '../../services/rosterService';

function RosterAiAnalysisModal({ roster, onClose }) {
  const [state, setState] = useState({
    loadedRosterId: null,
    data: null,
    error: null,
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
    if (!roster?.roster_id) {
      return undefined;
    }

    let ignore = false;
    const controller = new AbortController();

    getRosterAiAnalysis(roster.roster_id, { signal: controller.signal })
      .then((res) => {
        if (!ignore) {
          setState({
            loadedRosterId: roster.roster_id,
            data: res,
            error: null,
          });
        }
      })
      .catch((err) => {
        if (!ignore) {
          const parsed = parseRosterApiError(err);
          if (!parsed.isCanceled) {
            setState({
              loadedRosterId: roster.roster_id,
              data: null,
              error: parsed.message,
            });
          }
        }
      });

    return () => {
      ignore = true;
      controller.abort();
    };
  }, [roster?.roster_id]);

  const loading = Boolean(roster?.roster_id) && state.loadedRosterId !== roster?.roster_id;
  const data = !loading ? state.data : null;
  const errorMsg = !loading ? state.error : null;

  const modeBadge =
    data?.generation_mode === 'groq' || data?.generation_mode === 'gemini'
      ? 'AI Insights'
      : 'Automated Insights';

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-[1px]"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) {
          onClose();
        }
      }}
    >
      <div className="flex max-h-[90vh] w-full max-w-3xl flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-200 bg-gradient-to-r from-indigo-50/90 via-blue-50/70 to-sky-50/80 px-5 py-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-blue-600 to-indigo-600 text-white shadow-xs">
              <Sparkles className="h-4.5 w-4.5" />
            </div>
            <div>
              <h3 className="text-base font-bold text-slate-900">
                AI Roster Analysis — Easy-to-Understand Summary
              </h3>
              <p className="text-xs text-slate-600">
                Roster #{roster.roster_id} ({roster.roster_status}) explained in plain everyday words.
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            {data ? (
              <span className="hidden rounded-full border border-indigo-200 bg-white px-2.5 py-1 text-[11px] font-semibold text-indigo-700 sm:inline-flex">
                {modeBadge}
              </span>
            ) : null}
            <button
              type="button"
              onClick={onClose}
              className="inline-flex h-8 w-8 cursor-pointer items-center justify-center rounded-lg text-slate-400 hover:bg-white/80 hover:text-slate-700"
              aria-label="Close AI analysis dialog"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        <div className="flex-1 space-y-5 overflow-y-auto p-5">
          {loading ? (
            <div className="flex items-center justify-center gap-2.5 py-14 text-sm text-slate-600">
              <Loader2 className="h-5 w-5 animate-spin text-blue-600" />
              <span>Reading schedule coverage, shift balance, and rule checks...</span>
            </div>
          ) : errorMsg ? (
            <div
              role="alert"
              className="flex items-start gap-2.5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800"
            >
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
              <p>{errorMsg}</p>
            </div>
          ) : data ? (
            <>
              <div className="rounded-xl border border-blue-200 bg-gradient-to-br from-blue-50/70 via-white to-sky-50/60 p-4">
                <p className="text-sm font-bold text-slate-900">{data.headline}</p>
                <p className="mt-1.5 text-xs leading-relaxed text-slate-700">
                  <strong>What {data.roster_status} means:</strong> {data.status_explanation}
                </p>

                <div className="mt-3 grid grid-cols-2 gap-2.5 sm:grid-cols-4">
                  <div className="rounded-lg border border-slate-200/80 bg-white px-3 py-2">
                    <span className="block text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                      Coverage
                    </span>
                    <span className="text-sm font-bold text-blue-700 tabular-nums">
                      {data.metrics.coverage_pct}%
                    </span>
                  </div>
                  <div className="rounded-lg border border-slate-200/80 bg-white px-3 py-2">
                    <span className="block text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                      Filled / Needed
                    </span>
                    <span className="text-sm font-bold text-slate-900 tabular-nums">
                      {data.metrics.total_assigned_staff} / {data.metrics.total_required_staff}
                    </span>
                  </div>
                  <div className="rounded-lg border border-slate-200/80 bg-white px-3 py-2">
                    <span className="block text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                      Open Gaps
                    </span>
                    <span
                      className={`text-sm font-bold tabular-nums ${
                        data.metrics.total_shortage > 0 ? 'text-amber-700' : 'text-emerald-700'
                      }`}
                    >
                      {data.metrics.total_shortage}
                    </span>
                  </div>
                  <div className="rounded-lg border border-slate-200/80 bg-white px-3 py-2">
                    <span className="block text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                      Days Per Person
                    </span>
                    <span className="text-sm font-bold text-indigo-700 tabular-nums">
                      {data.metrics.min_working_days}–{data.metrics.max_working_days}d
                    </span>
                  </div>
                </div>
              </div>

              {data.ai_summary ? (
                <div className="rounded-xl border border-indigo-200 bg-indigo-50/45 p-4">
                  <div className="mb-2 flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-indigo-900">
                    <Sparkles className="h-3.5 w-3.5 text-indigo-600" />
                    <span>{modeBadge} Summary</span>
                  </div>
                  <PlainAiNarrative text={data.ai_summary} />
                </div>
              ) : null}

              <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                <div className="rounded-xl border border-emerald-200 bg-emerald-50/40 p-4">
                  <h4 className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-emerald-900">
                    <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                    <span>What Looks Good</span>
                  </h4>
                  <ul className="mt-2.5 space-y-2 text-xs text-slate-700">
                    {(data.strengths || []).map((item) => (
                      <li key={item} className="flex items-start gap-2">
                        <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-500" />
                        <span className="leading-relaxed">{item}</span>
                      </li>
                    ))}
                  </ul>
                </div>

                <div className="rounded-xl border border-amber-200 bg-amber-50/45 p-4">
                  <h4 className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-amber-900">
                    <AlertTriangle className="h-4 w-4 text-amber-600" />
                    <span>What Needs Attention</span>
                  </h4>
                  {(data.attention_needed || []).length === 0 ? (
                    <p className="mt-2.5 text-xs leading-relaxed text-emerald-800">
                      Nothing urgent stands out right now — staffing levels and shift balance look healthy.
                    </p>
                  ) : (
                    <ul className="mt-2.5 space-y-2 text-xs text-slate-700">
                      {data.attention_needed.map((item) => (
                        <li key={item} className="flex items-start gap-2">
                          <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-amber-500" />
                          <span className="leading-relaxed">{item}</span>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>

              {(data.step_by_step_next_actions || []).length > 0 ? (
                <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-4">
                  <h4 className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-slate-800">
                    <ListChecks className="h-4 w-4 text-blue-600" />
                    <span>Easy Step-by-Step Next Actions</span>
                  </h4>
                  <ol className="mt-2.5 space-y-2">
                    {data.step_by_step_next_actions.map((step, index) => (
                      <li
                        key={step}
                        className="flex items-start gap-2.5 rounded-lg border border-slate-200/80 bg-white px-3 py-2 text-xs text-slate-700"
                      >
                        <span className="inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-blue-600 text-[11px] font-bold text-white">
                          {index + 1}
                        </span>
                        <span className="leading-relaxed">{step}</span>
                      </li>
                    ))}
                  </ol>
                </div>
              ) : null}
            </>
          ) : null}
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2.5 border-t border-slate-200 bg-slate-50 px-5 py-3">
          <Link
            to={`/roster-validation?roster_id=${roster.roster_id}`}
            onClick={onClose}
            className="inline-flex items-center gap-1.5 text-xs font-semibold text-indigo-700 hover:underline"
          >
            <span>Open Validation &amp; Conflict Advisor</span>
            <ArrowRight className="h-3.5 w-3.5" />
          </Link>

          <button
            type="button"
            onClick={onClose}
            className="inline-flex h-9 cursor-pointer items-center rounded-lg border border-slate-200 bg-white px-4 text-xs font-semibold text-slate-700 hover:bg-slate-100"
          >
            Close
          </button>
        </div>
      </div>
    </div>
  );
}

export default RosterAiAnalysisModal;
