import { useEffect, useRef, useState } from 'react';
import {
  AlertCircle,
  AlertTriangle,
  Loader2,
  ShieldAlert,
  Trash2,
  X,
} from 'lucide-react';
import {
  deleteRosterEntry,
  parseRosterApiError,
} from '../../services/rosterService';
import { formatRosterMonthName } from '../../utils/rosterUtils';

const ENTRY_DELETE_FALLBACKS = {
  400: 'Deletion failed roster status or request checks.',
  404: 'Roster entry could not be found. It may have already been deleted.',
  409: 'Deletion is blocked because this roster entry is referenced by an existing validation conflict.',
  422: 'Delete request parameters failed validation.',
  500: 'Server error while deleting the roster entry.',
};

function DeleteRosterEntryDialog({ roster, entry, onClose, onSuccess }) {
  const periodLabel = `${formatRosterMonthName(roster.month)} ${roster.year}`;

  const [changedBy, setChangedBy] = useState('');
  const [formError, setFormError] = useState(null);
  const [deleteError, setDeleteError] = useState(null);
  const [deleting, setDeleting] = useState(false);

  const isDeletingRef = useRef(false);
  const deleteControllerRef = useRef(null);

  useEffect(() => {
    const handleKeyDown = (event) => {
      if (event.key === 'Escape' && !isDeletingRef.current) {
        onClose();
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => {
      window.removeEventListener('keydown', handleKeyDown);
    };
  }, [onClose]);

  useEffect(() => {
    return () => {
      if (deleteControllerRef.current) {
        deleteControllerRef.current.abort();
      }
    };
  }, []);

  const handleConfirmDelete = async (event) => {
    event.preventDefault();

    if (isDeletingRef.current || deleting) {
      return;
    }

    const trimmedChangedBy = changedBy.trim();
    if (trimmedChangedBy.length > 100) {
      setFormError('Changed By cannot exceed 100 characters.');
      setDeleteError(null);
      return;
    }

    setFormError(null);
    setDeleteError(null);
    isDeletingRef.current = true;
    setDeleting(true);

    const controller = new AbortController();
    deleteControllerRef.current = controller;

    try {
      const result = await deleteRosterEntry(
        entry.entry_id,
        { changed_by: trimmedChangedBy || undefined },
        { signal: controller.signal }
      );
      if (controller.signal.aborted) {
        return;
      }
      isDeletingRef.current = false;
      setDeleting(false);
      onSuccess(result, entry);
    } catch (error) {
      isDeletingRef.current = false;
      setDeleting(false);
      if (controller.signal.aborted) {
        return;
      }
      const parsed = parseRosterApiError(error, {
        fallbackMessages: ENTRY_DELETE_FALLBACKS,
      });
      if (parsed.isCanceled) {
        return;
      }
      setDeleteError(parsed);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/45 p-4 backdrop-blur-[1px]"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget && !deleting) {
          onClose();
        }
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="delete-roster-entry-title"
        className="flex max-h-[92vh] w-full max-w-lg flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xl"
      >
        <div className="flex items-start justify-between gap-4 border-b border-slate-200 px-6 py-4">
          <div className="flex items-start gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-rose-50 text-rose-600">
              <AlertTriangle className="h-5 w-5" />
            </div>
            <div>
              <h2
                id="delete-roster-entry-title"
                className="text-lg font-semibold text-slate-900"
              >
                Delete Roster Entry
              </h2>
              <p className="mt-0.5 text-xs text-slate-500">
                Roster #{roster.roster_id} • {periodLabel} •{' '}
                {roster.roster_status} v{roster.version}
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            disabled={deleting}
            aria-label="Close Delete Roster Entry dialog"
            className="inline-flex h-8 w-8 cursor-pointer items-center justify-center rounded-lg border border-slate-200 bg-white text-slate-500 transition hover:bg-slate-50 hover:text-slate-700 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={handleConfirmDelete} className="flex flex-col" noValidate>
          <div className="space-y-4 px-6 py-5">
            <p className="text-sm text-slate-700">
              Are you sure you want to permanently delete this entry from the
              Draft roster? A <code className="text-xs">DELETE</code> audit
              record will be preserved before removal.
            </p>

            <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 text-sm">
              <dl className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                <div>
                  <dt className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                    Entry ID
                  </dt>
                  <dd className="mt-0.5 font-semibold text-slate-900 tabular-nums">
                    #{entry.entry_id}
                  </dd>
                </div>

                <div>
                  <dt className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                    Date
                  </dt>
                  <dd className="mt-0.5 font-medium text-slate-900 tabular-nums">
                    {entry.roster_date}
                  </dd>
                </div>

                <div>
                  <dt className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                    Employee
                  </dt>
                  <dd className="mt-0.5 font-medium text-slate-900">
                    {entry.employee?.full_name || 'Unknown Employee'}
                    {entry.employee?.employee_code && (
                      <span className="ml-1.5 text-xs text-slate-500">
                        ({entry.employee.employee_code})
                      </span>
                    )}
                  </dd>
                </div>

                <div>
                  <dt className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                    Schedule Status
                  </dt>
                  <dd className="mt-0.5 font-medium text-slate-900">
                    {entry.schedule_status}
                  </dd>
                </div>
              </dl>
            </div>

            {formError && (
              <div
                role="alert"
                className="flex items-start gap-2.5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800"
              >
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
                <span>{formError}</span>
              </div>
            )}

            {deleteError && (
              <div
                role="alert"
                className={`flex items-start gap-2.5 rounded-xl border px-4 py-3 text-sm ${
                  deleteError.status === 409
                    ? 'border-amber-300 bg-amber-50 text-amber-950'
                    : 'border-rose-200 bg-rose-50 text-rose-800'
                }`}
              >
                {deleteError.status === 409 ? (
                  <ShieldAlert className="mt-0.5 h-5 w-5 shrink-0 text-amber-700" />
                ) : (
                  <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-rose-600" />
                )}
                <div>
                  <p className="font-semibold">
                    {deleteError.status === 409
                      ? 'Deletion Blocked by Validation Conflict'
                      : deleteError.status === 404
                        ? 'Entry Not Found'
                        : 'Unable to Delete Entry'}
                  </p>
                  <p className="mt-1 text-xs sm:text-sm">
                    {deleteError.message}
                  </p>
                  {deleteError.status === 409 && (
                    <p className="mt-1.5 text-xs text-amber-900">
                      This entry cannot be removed while existing validation
                      conflict records reference it. Re-validate or resolve the
                      conflict records before retrying deletion.
                    </p>
                  )}
                </div>
              </div>
            )}

            <div className="flex flex-col gap-1.5">
              <label
                htmlFor="delete-entry-changed-by"
                className="text-xs font-semibold uppercase tracking-wide text-slate-600"
              >
                Changed By <span className="text-slate-400">(Optional)</span>
              </label>
              <input
                id="delete-entry-changed-by"
                type="text"
                maxLength={100}
                placeholder="e.g. ops_manager"
                value={changedBy}
                onChange={(event) => {
                  setChangedBy(event.target.value);
                  setFormError(null);
                  setDeleteError(null);
                }}
                disabled={deleting}
                className="h-10 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800 outline-none transition focus:border-blue-600 focus:ring-2 focus:ring-blue-100 disabled:cursor-not-allowed disabled:bg-slate-50"
              />
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-end gap-2.5 border-t border-slate-200 bg-slate-50 px-6 py-4">
            <button
              type="button"
              onClick={onClose}
              disabled={deleting}
              className="inline-flex h-10 cursor-pointer items-center rounded-lg border border-slate-200 bg-white px-4 text-sm font-medium text-slate-700 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
            >
              Cancel
            </button>

            <button
              type="submit"
              disabled={deleting}
              className="inline-flex h-10 cursor-pointer items-center gap-2 rounded-lg bg-rose-600 px-4 text-sm font-semibold text-white transition hover:bg-rose-700 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {deleting ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Trash2 className="h-4 w-4" />
              )}
              <span>{deleting ? 'Deleting...' : 'Confirm Delete'}</span>
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

export default DeleteRosterEntryDialog;
