import { useEffect, useState } from 'react';
import { AlertCircle, BellRing, Loader2, ShieldAlert } from 'lucide-react';
import {
  amendPublishedRoster,
  getBackupRecommendations,
  parseRosterApiError,
} from '../../services/rosterService';
import MasterModalShell from '../master/MasterModalShell';

function AmendPublishedEntryModal({ roster, entry, onClose, onSuccess }) {
  const [selectedBackupKey, setSelectedBackupKey] = useState('');
  const [reason, setReason] = useState('');
  const [changedBy, setChangedBy] = useState('');
  const [backups, setBackups] = useState([]);
  const [loadingBackups, setLoadingBackups] = useState(true);
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState(null);

  useEffect(() => {
    let ignore = false;
    getBackupRecommendations({
      process_id: entry.process.process_id,
      roster_date: entry.roster_date,
      roster_id: roster.roster_id,
      exclude_employee_id: [entry.employee.employee_id],
      limit: 20,
    })
      .then((res) => {
        if (!ignore) {
          setBackups(res?.eligible_backups || []);
          setLoadingBackups(false);
        }
      })
      .catch(() => {
        if (!ignore) {
          setLoadingBackups(false);
        }
      });
    return () => {
      ignore = true;
    };
  }, [entry.employee.employee_id, entry.process.process_id, entry.roster_date, roster.roster_id]);

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (busy) {
      return;
    }
    if (!reason.trim()) {
      setErrorMsg('Please enter an emergency amendment reason.');
      return;
    }
    if (!selectedBackupKey) {
      setErrorMsg('Please select a replacement backup employee.');
      return;
    }

    const [empIdStr, assignIdStr] = selectedBackupKey.split(':');
    setErrorMsg(null);
    setBusy(true);
    try {
      const result = await amendPublishedRoster(roster.roster_id, {
        entry_id: entry.entry_id,
        new_employee_id: Number(empIdStr),
        new_assignment_id: Number(assignIdStr),
        reason: reason.trim(),
        changed_by: changedBy.trim() || null,
      });
      onSuccess?.(result);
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
      title="Emergency Amend Published Roster Entry"
      subtitle={`Entry #${entry.entry_id} · ${entry.roster_date} · ${entry.process.process_name}`}
      icon={ShieldAlert}
      busy={busy}
      maxWidthClass="max-w-lg"
      onClose={onClose}
      footer={
        <>
          <button
            type="button"
            onClick={onClose}
            disabled={busy}
            className="inline-flex h-9 cursor-pointer items-center rounded-lg border border-slate-200 bg-white px-4 text-sm font-medium text-slate-700 hover:bg-slate-50"
          >
            Cancel
          </button>
          <button
            type="submit"
            form="amend-published-form"
            disabled={busy}
            className="inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-xl bg-gradient-to-r from-amber-600 to-rose-600 px-4 text-sm font-semibold text-white shadow-xs hover:from-amber-700 hover:to-rose-700 disabled:opacity-60"
          >
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <BellRing className="h-4 w-4" />}
            <span>Amend &amp; Emit Notification</span>
          </button>
        </>
      }
    >
      <form id="amend-published-form" onSubmit={handleSubmit} className="space-y-4">
        <div className="rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-xs text-amber-900">
          Currently scheduled: <strong>{entry.employee.full_name}</strong> ({entry.employee.employee_code}). Amending a Published roster logs a mandatory audit trail entry and broadcasts an operational notification.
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
            Replacement Eligible Backup
          </label>
          {loadingBackups ? (
            <p className="text-xs text-slate-500">Finding ranked backups...</p>
          ) : (
            <select
              value={selectedBackupKey}
              onChange={(e) => setSelectedBackupKey(e.target.value)}
              className="h-9 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800 outline-none focus:border-blue-600"
            >
              <option value="">Select eligible replacement...</option>
              {backups.map((b) => (
                <option
                  key={b.employee_id}
                  value={`${b.employee_id}:${b.assignment_id}`}
                >
                  #{b.fairness_rank} {b.full_name} ({b.employee_code}) · Score {b.suitability_score}
                </option>
              ))}
            </select>
          )}
        </div>

        <div>
          <label className="mb-1 block text-xs font-semibold text-slate-700 uppercase">
            Emergency Amendment Reason *
          </label>
          <input
            type="text"
            required
            maxLength={500}
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder="e.g. Sudden medical absence coverage"
            className="h-9 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800 outline-none focus:border-blue-600"
          />
        </div>

        <div>
          <label className="mb-1 block text-xs font-semibold text-slate-700 uppercase">
            Amended By (Optional)
          </label>
          <input
            type="text"
            maxLength={100}
            value={changedBy}
            onChange={(e) => setChangedBy(e.target.value)}
            placeholder="e.g. Ops Manager"
            className="h-9 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800 outline-none focus:border-blue-600"
          />
        </div>
      </form>
    </MasterModalShell>
  );
}

export default AmendPublishedEntryModal;
