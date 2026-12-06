import { AlertTriangle, Archive, Loader2, Trash2 } from 'lucide-react';
import MasterModalShell from './MasterModalShell';

function MasterConfirmDeleteDialog({
  entityLabel,
  recordTitle,
  recordMeta,
  status,
  busy = false,
  error = null,
  onConfirmDelete,
  onDeactivateInstead = null,
  onClose,
}) {
  const isConflict = error?.status === 409;
  const canDeactivateInstead =
    isConflict &&
    typeof onDeactivateInstead === 'function' &&
    String(status || '').toLowerCase() === 'active';

  return (
    <MasterModalShell
      title={`Delete ${entityLabel}`}
      subtitle="Permanent removal when no dependent records exist"
      icon={Trash2}
      busy={busy}
      maxWidthClass="max-w-md"
      onClose={onClose}
      footer={
        <>
          <button
            type="button"
            onClick={onClose}
            disabled={busy}
            className="inline-flex h-9 cursor-pointer items-center rounded-lg border border-slate-200 bg-white px-4 text-sm font-medium text-slate-700 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
          >
            Cancel
          </button>

          {canDeactivateInstead ? (
            <button
              type="button"
              onClick={onDeactivateInstead}
              disabled={busy}
              className="inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-lg bg-blue-600 px-4 text-sm font-semibold text-white shadow-xs transition hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {busy ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Archive className="h-4 w-4" />
              )}
              <span>Deactivate Instead</span>
            </button>
          ) : (
            <button
              type="button"
              onClick={onConfirmDelete}
              disabled={busy}
              className="inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-lg bg-rose-600 px-4 text-sm font-medium text-white shadow-xs transition hover:bg-rose-700 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {busy ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Trash2 className="h-4 w-4" />
              )}
              <span>Confirm Delete</span>
            </button>
          )}
        </>
      }
    >
      <div className="space-y-4 text-sm text-slate-600">
        <p>
          Are you sure you want to permanently delete{' '}
          <strong className="font-semibold text-slate-900">{recordTitle}</strong>
          ?
        </p>

        {recordMeta ? (
          <div className="rounded-xl border border-slate-200 bg-slate-50 px-4 py-3 text-xs text-slate-600">
            {recordMeta}
          </div>
        ) : null}

        {error ? (
          <div
            role="alert"
            className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800"
          >
            <div className="flex items-start gap-2.5">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
              <div className="space-y-1">
                <p className="font-medium text-rose-900">
                  {isConflict
                    ? 'Cannot delete while referenced'
                    : 'Delete failed'}
                </p>
                <p className="leading-relaxed">{error.message}</p>
                {canDeactivateInstead ? (
                  <p className="text-xs text-rose-700">
                    Use <strong>Deactivate Instead</strong> to set status to{' '}
                    <strong>Inactive</strong> without breaking historical records.
                  </p>
                ) : null}
              </div>
            </div>
          </div>
        ) : (
          <p className="text-xs leading-relaxed text-slate-500">
            Records linked to existing schedules, leaves, processes, members, or
            assignments cannot be deleted and must be set to{' '}
            <strong className="font-medium text-slate-700">Inactive</strong>{' '}
            instead.
          </p>
        )}
      </div>
    </MasterModalShell>
  );
}

export default MasterConfirmDeleteDialog;
