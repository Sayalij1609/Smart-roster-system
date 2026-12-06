import { useEffect, useState } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  ClipboardCheck,
  Loader2,
  Send,
  XCircle,
} from 'lucide-react';
import {
  getRosterApprovals,
  parseRosterApiError,
  reviewRosterApprovalStage,
  submitRosterForApproval,
} from '../../services/rosterService';
import { formatRosterMonthName } from '../../utils/rosterUtils';
import MasterModalShell from '../master/MasterModalShell';

function RosterApprovalModal({ roster, actionType, onClose, onSuccess }) {
  // actionType: 'submit' | 'pod' | 'ops'
  const [actorName, setActorName] = useState('');
  const [comments, setComments] = useState('');
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState(null);
  const [history, setHistory] = useState([]);
  const [loadingHistory, setLoadingHistory] = useState(true);

  useEffect(() => {
    let ignore = false;
    getRosterApprovals(roster.roster_id)
      .then((res) => {
        if (!ignore) {
          setHistory(res?.approvals || []);
          setLoadingHistory(false);
        }
      })
      .catch(() => {
        if (!ignore) {
          setLoadingHistory(false);
        }
      });
    return () => {
      ignore = true;
    };
  }, [roster.roster_id]);

  const titleMap = {
    submit: 'Submit Roster for Pod Lead Approval',
    pod: 'Pod Lead Approval Review',
    ops: 'Operations Manager Final Sign-Off',
  };

  const handleAction = async (decision = null) => {
    if (busy) {
      return;
    }
    setErrorMsg(null);
    setBusy(true);
    try {
      let updated;
      if (actionType === 'submit') {
        updated = await submitRosterForApproval(roster.roster_id, {
          submitted_by: actorName.trim() || null,
          comments: comments.trim() || null,
        });
      } else {
        const stage = actionType === 'pod' ? 'Pod Lead' : 'Operations Manager';
        updated = await reviewRosterApprovalStage(roster.roster_id, stage, {
          decision,
          reviewer_name: actorName.trim() || null,
          comments: comments.trim() || null,
        });
      }
      onSuccess?.(updated);
    } catch (err) {
      const parsed = parseRosterApiError(err);
      if (!parsed.isCanceled) {
        setErrorMsg(parsed.message);
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <MasterModalShell
      title={titleMap[actionType] || 'Roster Approval Workflow'}
      subtitle={`Roster #${roster.roster_id} · ${formatRosterMonthName(roster.month)} ${roster.year} v${roster.version} (${roster.roster_status})`}
      icon={ClipboardCheck}
      busy={busy}
      maxWidthClass="max-w-xl"
      onClose={onClose}
      footer={
        <div className="flex w-full flex-wrap items-center justify-end gap-2">
          <button
            type="button"
            onClick={onClose}
            disabled={busy}
            className="inline-flex h-9 cursor-pointer items-center rounded-lg border border-slate-200 bg-white px-4 text-sm font-medium text-slate-700 hover:bg-slate-50"
          >
            Cancel
          </button>

          {actionType === 'submit' ? (
            <button
              type="button"
              onClick={() => handleAction()}
              disabled={busy}
              className="inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-xl bg-gradient-to-r from-blue-600 to-indigo-600 px-4 text-sm font-semibold text-white shadow-xs hover:from-blue-700 hover:to-indigo-700 disabled:opacity-60"
            >
              {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Send className="h-4 w-4" />}
              <span>Submit for Review</span>
            </button>
          ) : (
            <>
              <button
                type="button"
                onClick={() => handleAction('Rejected')}
                disabled={busy}
                className="inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-lg border border-rose-300 bg-rose-50 px-3.5 text-sm font-semibold text-rose-700 hover:bg-rose-100 disabled:opacity-60"
              >
                <XCircle className="h-4 w-4" />
                <span>Reject to Draft</span>
              </button>
              <button
                type="button"
                onClick={() => handleAction('Approved')}
                disabled={busy}
                className="inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-xl bg-gradient-to-r from-emerald-600 to-teal-600 px-4 text-sm font-semibold text-white shadow-xs hover:from-emerald-700 hover:to-teal-700 disabled:opacity-60"
              >
                {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <CheckCircle2 className="h-4 w-4" />}
                <span>Approve Stage</span>
              </button>
            </>
          )}
        </div>
      }
    >
      <div className="space-y-4">
        <div className="grid grid-cols-4 gap-1.5 rounded-xl border border-slate-200 bg-slate-50 p-2.5 text-center text-[11px] font-semibold">
          {['Draft', 'Pending Pod Approval', 'Pending Ops Approval', 'Approved'].map((step) => {
            const active = roster.roster_status === step;
            return (
              <div
                key={step}
                className={`rounded-lg px-2 py-1.5 ${
                  active
                    ? 'bg-gradient-to-r from-blue-600 to-indigo-600 text-white shadow-2xs'
                    : 'bg-white text-slate-500'
                }`}
              >
                {step.replace('Pending ', '')}
              </div>
            );
          })}
        </div>

        {errorMsg ? (
          <div
            role="alert"
            className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs text-rose-800"
          >
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
            <p>{errorMsg}</p>
          </div>
        ) : null}

        <div>
          <label className="mb-1 block text-xs font-semibold text-slate-700 uppercase">
            {actionType === 'submit' ? 'Submitted By' : 'Reviewer Name'}
          </label>
          <input
            type="text"
            maxLength={100}
            value={actorName}
            onChange={(e) => setActorName(e.target.value)}
            placeholder={
              actionType === 'pod'
                ? 'e.g. Pod Lead Name'
                : actionType === 'ops'
                  ? 'e.g. Operations Manager Name'
                  : 'e.g. Roster Coordinator'
            }
            className="h-9 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800 outline-none focus:border-blue-600"
          />
        </div>

        <div>
          <label className="mb-1 block text-xs font-semibold text-slate-700 uppercase">
            Review Comments / Notes
          </label>
          <textarea
            rows={2}
            maxLength={1000}
            value={comments}
            onChange={(e) => setComments(e.target.value)}
            placeholder="Optional notes recorded with this approval step..."
            className="w-full rounded-lg border border-slate-200 bg-white p-2.5 text-sm text-slate-800 outline-none focus:border-blue-600"
          />
        </div>

        <div>
          <h4 className="text-xs font-bold uppercase tracking-wide text-slate-600">
            Approval Audit Trail
          </h4>
          {loadingHistory ? (
            <p className="mt-1.5 text-xs text-slate-500">Loading history...</p>
          ) : history.length === 0 ? (
            <p className="mt-1.5 text-xs text-slate-500">No review decisions logged yet.</p>
          ) : (
            <div className="mt-2 max-h-40 space-y-1.5 overflow-y-auto">
              {history.map((item) => (
                <div
                  key={item.approval_id}
                  className="flex items-start justify-between rounded-lg border border-slate-200 bg-slate-50/70 px-3 py-2 text-xs"
                >
                  <div>
                    <span className="font-semibold text-slate-900">{item.stage}</span> ·{' '}
                    <span
                      className={
                        item.decision === 'Approved'
                          ? 'font-semibold text-emerald-700'
                          : item.decision === 'Rejected'
                            ? 'font-semibold text-rose-700'
                            : 'font-semibold text-sky-700'
                      }
                    >
                      {item.decision}
                    </span>
                    {item.reviewer_name ? ` by ${item.reviewer_name}` : ''}
                    {item.comments ? (
                      <p className="mt-0.5 text-slate-600">{item.comments}</p>
                    ) : null}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </MasterModalShell>
  );
}

export default RosterApprovalModal;
