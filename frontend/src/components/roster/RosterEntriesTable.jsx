import { CalendarX2, Pencil, ShieldAlert, Trash2 } from 'lucide-react';

const SCHEDULE_STATUS_BADGES = {
  Working: 'border-emerald-200 bg-emerald-50 text-emerald-700',
  'Weekly Off': 'border-slate-200 bg-slate-100 text-slate-700',
  Leave: 'border-amber-200 bg-amber-50 text-amber-800',
  'Comp-Off': 'border-sky-200 bg-sky-50 text-sky-700',
  'Public Holiday Off': 'border-indigo-200 bg-indigo-50 text-indigo-700',
};

function formatShiftWindow(shiftStart, shiftEnd) {
  if (!shiftStart && !shiftEnd) {
    return '—';
  }
  if (shiftStart && shiftEnd) {
    return `${shiftStart} – ${shiftEnd}`;
  }
  return shiftStart || shiftEnd;
}

function RosterEntriesTable({
  entries,
  rosterStatus,
  hasActiveFilters,
  onClearFilters,
  onEditEntry,
  onDeleteEntry,
  onAmendEntry,
}) {
  const isDraft = rosterStatus === 'Draft';
  const isPublished = rosterStatus === 'Published';
  const canEdit = isDraft && typeof onEditEntry === 'function';
  const canDelete = isDraft && typeof onDeleteEntry === 'function';
  const canAmend = isPublished && typeof onAmendEntry === 'function';
  const editTooltip = isDraft
    ? 'Edit roster entry'
    : `Read-only: ${rosterStatus} rosters cannot be edited`;
  const deleteTooltip = isDraft
    ? 'Delete roster entry'
    : `Read-only: ${rosterStatus} rosters cannot be deleted`;

  if (!entries || entries.length === 0) {
    return (
      <section className="rounded-2xl border border-slate-200 bg-white p-8 text-center shadow-xs">
        <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-full border border-blue-200 bg-blue-50 text-blue-600">
          <CalendarX2 className="h-5 w-5" />
        </div>
        <h3 className="mt-3 text-base font-bold text-slate-900">
          {hasActiveFilters
            ? 'No roster entries match the selected filters'
            : 'No roster entries found for this roster'}
        </h3>
        <p className="mx-auto mt-1.5 max-w-lg text-sm text-slate-600">
          {hasActiveFilters
            ? 'Try widening the date range, clearing ID filters, or resetting all filters to view all entries in this roster.'
            : isDraft
              ? 'This roster currently contains 0 entries in the database. Use Auto-Generate Roster or Add Entry above to schedule shifts.'
              : 'This roster currently contains 0 entries in the database.'}
        </p>
        {hasActiveFilters && (
          <button
            type="button"
            onClick={onClearFilters}
            className="mt-4 inline-flex cursor-pointer items-center rounded-lg border border-blue-200 bg-blue-50 px-3.5 py-2 text-xs font-semibold text-blue-700 transition hover:bg-blue-100"
          >
            Clear All Filters
          </button>
        )}
      </section>
    );
  }

  return (
    <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xs">
      <div className="flex flex-col gap-1 border-b border-slate-200 px-5 py-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h3 className="text-base font-semibold text-slate-900">
            Roster Entries
          </h3>
          <p className="mt-0.5 text-xs text-slate-500">
            Showing {entries.length} {entries.length === 1 ? 'entry' : 'entries'}{' '}
            on this page.{' '}
            {isDraft
              ? 'Click Edit or Delete on a row to update or remove entries.'
              : 'Read-only view: Edit and Delete are disabled for non-Draft rosters.'}
          </p>
        </div>
      </div>

      <div className="overflow-x-auto">
        <table className="min-w-full divide-y divide-slate-200 text-left text-sm">
          <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wide text-slate-500">
            <tr>
              <th className="px-4 py-3">Entry ID</th>
              <th className="px-4 py-3">Date</th>
              <th className="px-4 py-3">Employee</th>
              <th className="px-4 py-3">Process</th>
              <th className="px-4 py-3">Brand</th>
              <th className="px-4 py-3">Assignment</th>
              <th className="px-4 py-3">Shift Timing</th>
              <th className="px-4 py-3">Schedule Status</th>
              <th className="px-4 py-3">Source</th>
              <th className="px-4 py-3 text-right">Actions</th>
            </tr>
          </thead>

          <tbody className="divide-y divide-slate-200 bg-white">
            {entries.map((entry) => {
              const statusBadge =
                SCHEDULE_STATUS_BADGES[entry.schedule_status] ||
                'border-slate-200 bg-slate-100 text-slate-700';

              return (
                <tr
                  key={entry.entry_id}
                  className="transition hover:bg-slate-50/70"
                >
                  <td className="whitespace-nowrap px-4 py-3.5 font-medium text-slate-700 tabular-nums">
                    #{entry.entry_id}
                  </td>

                  <td className="whitespace-nowrap px-4 py-3.5 font-medium text-slate-900 tabular-nums">
                    {entry.roster_date}
                  </td>

                  <td className="px-4 py-3.5">
                    <div className="font-medium text-slate-900">
                      {entry.employee?.full_name || 'Unknown Employee'}
                    </div>
                    <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-xs text-slate-500">
                      <span className="tabular-nums">
                        {entry.employee?.employee_code || '—'}
                      </span>
                      {entry.employee?.status && (
                        <>
                          <span aria-hidden="true">•</span>
                          <span>{entry.employee.status}</span>
                        </>
                      )}
                    </div>
                  </td>

                  <td className="px-4 py-3.5">
                    <div className="font-medium text-slate-800">
                      {entry.process?.process_name || '—'}
                    </div>
                    <div className="mt-0.5 text-xs text-slate-500">
                      {entry.process?.process_code || '—'}
                    </div>
                  </td>

                  <td className="px-4 py-3.5">
                    <div className="font-medium text-slate-800">
                      {entry.brand?.brand_name || '—'}
                    </div>
                    <div className="mt-0.5 text-xs text-slate-500">
                      {entry.brand?.brand_code || '—'}
                    </div>
                  </td>

                  <td className="whitespace-nowrap px-4 py-3.5">
                    <span className="font-medium text-slate-700 tabular-nums">
                      #{entry.assignment?.assignment_id ?? '—'}
                    </span>
                    {entry.assignment?.status && (
                      <div className="mt-0.5 text-xs text-slate-500">
                        {entry.assignment.status}
                      </div>
                    )}
                  </td>

                  <td className="whitespace-nowrap px-4 py-3.5 text-slate-700 tabular-nums">
                    {formatShiftWindow(entry.shift_start, entry.shift_end)}
                  </td>

                  <td className="whitespace-nowrap px-4 py-3.5">
                    <span
                      className={`inline-flex rounded-full border px-2.5 py-0.5 text-xs font-semibold ${statusBadge}`}
                    >
                      {entry.schedule_status}
                    </span>
                  </td>

                  <td className="whitespace-nowrap px-4 py-3.5">
                    {entry.is_manual_change ? (
                      <span className="inline-flex rounded-full border border-blue-200 bg-blue-50 px-2.5 py-0.5 text-xs font-semibold text-blue-700">
                        Manual
                      </span>
                    ) : (
                      <span className="inline-flex rounded-full border border-slate-200 bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-700">
                        Generated
                      </span>
                    )}
                  </td>

                  <td className="whitespace-nowrap px-4 py-3.5 text-right">
                    <div className="inline-flex items-center gap-1.5">
                      <button
                        type="button"
                        disabled={!canEdit}
                        onClick={() => canEdit && onEditEntry(entry)}
                        title={editTooltip}
                        aria-label={
                          canEdit
                            ? `Edit entry ${entry.entry_id}`
                            : `Edit entry ${entry.entry_id} (read-only)`
                        }
                        className={`inline-flex h-8 w-8 items-center justify-center rounded-lg border transition ${
                          canEdit
                            ? 'cursor-pointer border-slate-200 bg-white text-slate-700 hover:border-blue-300 hover:bg-blue-50 hover:text-blue-700'
                            : 'cursor-not-allowed border-slate-200 bg-slate-50 text-slate-400 opacity-70'
                        }`}
                      >
                        <Pencil className="h-3.5 w-3.5" />
                      </button>

                      {canAmend ? (
                        <button
                          type="button"
                          onClick={() => onAmendEntry(entry)}
                          title="Emergency amend published entry with audit & notification"
                          aria-label={`Amend published entry ${entry.entry_id}`}
                          className="inline-flex h-8 cursor-pointer items-center gap-1 rounded-lg border border-amber-300 bg-amber-50 px-2 text-xs font-semibold text-amber-800 transition hover:bg-amber-100"
                        >
                          <ShieldAlert className="h-3.5 w-3.5" />
                          <span>Amend</span>
                        </button>
                      ) : null}

                      <button
                        type="button"
                        disabled={!canDelete}
                        onClick={() => canDelete && onDeleteEntry(entry)}
                        title={deleteTooltip}
                        aria-label={
                          canDelete
                            ? `Delete entry ${entry.entry_id}`
                            : `Delete entry ${entry.entry_id} (read-only)`
                        }
                        className={`inline-flex h-8 w-8 items-center justify-center rounded-lg border transition ${
                          canDelete
                            ? 'cursor-pointer border-slate-200 bg-white text-slate-700 hover:border-rose-300 hover:bg-rose-50 hover:text-rose-700'
                            : 'cursor-not-allowed border-slate-200 bg-slate-50 text-slate-400 opacity-70'
                        }`}
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export default RosterEntriesTable;
