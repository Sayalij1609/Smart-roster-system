import { Eye, Loader2, Pencil, Power, Trash2 } from 'lucide-react';

function MasterRowActions({
  recordTitle,
  status,
  statusBusy = false,
  onView = null,
  onEdit,
  onToggleStatus = null,
  onDelete,
}) {
  const isActive = String(status || '').toLowerCase() === 'active';

  return (
    <div className="flex items-center justify-end gap-1.5">
      {onView ? (
        <button
          type="button"
          onClick={onView}
          title={`View ${recordTitle}`}
          aria-label={`View ${recordTitle}`}
          className="inline-flex h-8 w-8 cursor-pointer items-center justify-center rounded-lg border border-slate-200 bg-white text-slate-600 transition hover:border-sky-200 hover:bg-sky-50 hover:text-sky-700"
        >
          <Eye className="h-3.5 w-3.5" />
        </button>
      ) : null}

      <button
        type="button"
        onClick={onEdit}
        title={`Edit ${recordTitle}`}
        aria-label={`Edit ${recordTitle}`}
        className="inline-flex h-8 w-8 cursor-pointer items-center justify-center rounded-lg border border-slate-200 bg-white text-slate-600 transition hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700"
      >
        <Pencil className="h-3.5 w-3.5" />
      </button>

      {onToggleStatus ? (
        <button
          type="button"
          onClick={onToggleStatus}
          disabled={statusBusy}
          title={isActive ? `Deactivate ${recordTitle}` : `Activate ${recordTitle}`}
          aria-label={
            isActive ? `Deactivate ${recordTitle}` : `Activate ${recordTitle}`
          }
          className={`inline-flex h-8 cursor-pointer items-center gap-1 rounded-lg border px-2 text-xs font-medium transition disabled:cursor-not-allowed disabled:opacity-50 ${
            isActive
              ? 'border-amber-200 bg-amber-50 text-amber-800 hover:bg-amber-100'
              : 'border-emerald-200 bg-emerald-50 text-emerald-700 hover:bg-emerald-100'
          }`}
        >
          {statusBusy ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
          ) : (
            <Power className="h-3.5 w-3.5" />
          )}
          <span className="hidden xl:inline">
            {isActive ? 'Deactivate' : 'Activate'}
          </span>
        </button>
      ) : null}

      <button
        type="button"
        onClick={onDelete}
        title={`Delete ${recordTitle}`}
        aria-label={`Delete ${recordTitle}`}
        className="inline-flex h-8 w-8 cursor-pointer items-center justify-center rounded-lg border border-slate-200 bg-white text-slate-500 transition hover:border-rose-200 hover:bg-rose-50 hover:text-rose-700"
      >
        <Trash2 className="h-3.5 w-3.5" />
      </button>
    </div>
  );
}

export default MasterRowActions;
