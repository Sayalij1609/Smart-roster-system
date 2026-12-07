import { useState } from 'react';
import { Eye, History, Search } from 'lucide-react';
import MasterListSection from '../components/master/MasterListSection';
import MasterModalShell from '../components/master/MasterModalShell';
import MasterStatusBadge from '../components/master/MasterStatusBadge';
import { useDebouncedValue } from '../hooks/useDebouncedValue';
import { useMasterListQuery } from '../hooks/useMasterListQuery';
import { getAuditHistory, listRosters } from '../services/rosterService';
import { formatRosterMonthName } from '../utils/rosterUtils';

const PAGE_SIZE = 20;
const ACTION_OPTIONS = ['CREATE', 'UPDATE', 'DELETE'];

const ACTION_BADGE_STYLES = {
  CREATE: 'border-emerald-200 bg-emerald-50 text-emerald-700',
  UPDATE: 'border-amber-200 bg-amber-50 text-amber-800',
  DELETE: 'border-rose-200 bg-rose-50 text-rose-700',
};

function resolveInitialRosterFilter(initialRosterId) {
  if (initialRosterId) {
    return String(initialRosterId);
  }
  if (typeof window !== 'undefined') {
    const param = new URLSearchParams(window.location.search).get('roster_id');
    if (param && /^\d+$/.test(param.trim())) {
      return param.trim();
    }
  }
  return '';
}

function formatAuditTimestamp(isoString) {
  if (!isoString) {
    return '—';
  }
  const parsed = new Date(isoString);
  return Number.isNaN(parsed.getTime()) ? isoString : parsed.toLocaleString();
}

function AuditSnapshotModal({ auditRow, onClose }) {
  const actionStyle =
    ACTION_BADGE_STYLES[auditRow.change_action] ||
    'border-slate-200 bg-slate-100 text-slate-700';

  return (
    <MasterModalShell
      title={`Audit Record #${auditRow.audit_id}`}
      subtitle={`Roster #${auditRow.roster_id} (${formatRosterMonthName(auditRow.roster_month)} ${auditRow.roster_year} · v${auditRow.roster_version})`}
      icon={History}
      maxWidthClass="max-w-3xl"
      onClose={onClose}
      footer={
        <button
          type="button"
          onClick={onClose}
          className="inline-flex h-9 cursor-pointer items-center rounded-lg border border-slate-200 bg-white px-4 text-sm font-medium text-slate-700 transition hover:bg-slate-50"
        >
          Close
        </button>
      }
    >
      <div className="space-y-4">
        <div className="grid grid-cols-1 gap-3 rounded-xl border border-slate-200 bg-slate-50/70 p-4 text-xs sm:grid-cols-4">
          <div>
            <p className="font-semibold text-slate-500 uppercase">Action</p>
            <div className="mt-1">
              <span
                className={`inline-flex rounded-full border px-2.5 py-0.5 font-semibold ${actionStyle}`}
              >
                {auditRow.change_action}
              </span>
            </div>
          </div>

          <div>
            <p className="font-semibold text-slate-500 uppercase">Entry ID</p>
            <p className="mt-1 font-mono font-semibold text-slate-900">
              {auditRow.entry_id ? `#${auditRow.entry_id}` : 'NULL (Deleted)'}
            </p>
          </div>

          <div>
            <p className="font-semibold text-slate-500 uppercase">Changed By</p>
            <p className="mt-1 font-medium text-slate-800">
              {auditRow.changed_by || 'Unspecified'}
            </p>
          </div>

          <div>
            <p className="font-semibold text-slate-500 uppercase">Changed At</p>
            <p className="mt-1 font-medium text-slate-800 tabular-nums">
              {formatAuditTimestamp(auditRow.changed_at)}
            </p>
          </div>
        </div>

        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <div className="overflow-hidden rounded-xl border border-slate-200">
            <div className="border-b border-slate-200 bg-amber-50/60 px-4 py-2.5 text-xs font-bold text-amber-800 uppercase">
              Previous Snapshot (old_values)
            </div>
            <pre className="max-h-72 overflow-auto bg-white p-3.5 font-mono text-xs leading-relaxed text-slate-700">
              {auditRow.old_values
                ? JSON.stringify(auditRow.old_values, null, 2)
                : 'null (not applicable for CREATE)'}
            </pre>
          </div>

          <div className="overflow-hidden rounded-xl border border-slate-200">
            <div className="border-b border-slate-200 bg-sky-50/60 px-4 py-2.5 text-xs font-bold text-sky-800 uppercase">
              New Snapshot (new_values)
            </div>
            <pre className="max-h-72 overflow-auto bg-white p-3.5 font-mono text-xs leading-relaxed text-slate-700">
              {auditRow.new_values
                ? JSON.stringify(auditRow.new_values, null, 2)
                : 'null (not applicable for DELETE)'}
            </pre>
          </div>
        </div>
      </div>
    </MasterModalShell>
  );
}

function AuditHistoryPage({ initialRosterId = null }) {
  const [rosterFilter, setRosterFilter] = useState(() =>
    resolveInitialRosterFilter(initialRosterId)
  );
  const [actionFilter, setActionFilter] = useState('');
  const [actorInput, setActorInput] = useState('');
  const [entryIdInput, setEntryIdInput] = useState('');
  const [startDateFilter, setStartDateFilter] = useState('');
  const [endDateFilter, setEndDateFilter] = useState('');
  const [page, setPage] = useState(1);
  const [inspectedRow, setInspectedRow] = useState(null);

  const debouncedActor = useDebouncedValue(actorInput.trim(), 250);
  const parsedEntryId =
    entryIdInput.trim() && /^\d+$/.test(entryIdInput.trim())
      ? Number(entryIdInput.trim())
      : undefined;

  const rostersQuery = useMasterListQuery(listRosters, {
    page: 1,
    page_size: 200,
  });

  const auditQuery = useMasterListQuery(getAuditHistory, {
    roster_id: rosterFilter ? Number(rosterFilter) : undefined,
    entry_id: parsedEntryId,
    change_action: actionFilter,
    changed_by: debouncedActor,
    start_date: startDateFilter,
    end_date: endDateFilter,
    page,
    page_size: PAGE_SIZE,
  });

  const rosterOptions = rostersQuery.data?.rosters || [];
  const hasActiveFilters = Boolean(
    rosterFilter ||
      actionFilter ||
      actorInput ||
      entryIdInput ||
      startDateFilter ||
      endDateFilter
  );

  const handleClearFilters = () => {
    setRosterFilter('');
    setActionFilter('');
    setActorInput('');
    setEntryIdInput('');
    setStartDateFilter('');
    setEndDateFilter('');
    setPage(1);
  };

  return (
    <div className="space-y-4">
      <MasterListSection
        title="Roster Audit History"
        subtitle="Inspect CREATE, UPDATE, and DELETE historical shift snapshots with full before-and-after change records."
        icon={History}
        onRefresh={() => {
          auditQuery.reload();
          rostersQuery.reload();
        }}
        loading={auditQuery.loading}
        error={auditQuery.error}
        items={auditQuery.items}
        pagination={auditQuery.pagination}
        itemLabel="Audit Records"
        hasActiveFilters={hasActiveFilters}
        onClearFilters={handleClearFilters}
        onPageChange={setPage}
        emptyTitle="No audit records found"
        emptyDescription="Audit records are created automatically whenever entries are added, edited, or deleted on Draft rosters."
        filters={
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-6">
            <select
              aria-label="Filter audit history by roster"
              value={rosterFilter}
              onChange={(e) => {
                setRosterFilter(e.target.value);
                setPage(1);
              }}
              className="h-9 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-700 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none lg:col-span-2"
            >
              <option value="">All Rosters</option>
              {rosterOptions.map((r) => (
                <option key={r.roster_id} value={String(r.roster_id)}>
                  {`Roster #${r.roster_id} — ${formatRosterMonthName(r.month)} ${r.year} (v${r.version} · ${r.roster_status})`}
                </option>
              ))}
            </select>

            <select
              aria-label="Filter audit history by action"
              value={actionFilter}
              onChange={(e) => {
                setActionFilter(e.target.value);
                setPage(1);
              }}
              className="h-9 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-700 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            >
              <option value="">All Actions</option>
              {ACTION_OPTIONS.map((act) => (
                <option key={act} value={act}>
                  {act}
                </option>
              ))}
            </select>

            <div className="relative">
              <Search className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-slate-400" />
              <input
                type="search"
                aria-label="Filter by actor changed_by"
                value={actorInput}
                onChange={(e) => {
                  setActorInput(e.target.value);
                  setPage(1);
                }}
                placeholder="Actor (changed_by)..."
                className="h-9 w-full rounded-lg border border-slate-200 bg-white pr-3 pl-9 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
              />
            </div>

            <input
              type="date"
              aria-label="Audit history from date"
              title="From date"
              value={startDateFilter}
              onChange={(e) => {
                setStartDateFilter(e.target.value);
                setPage(1);
              }}
              className="h-9 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-700 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            />

            <input
              type="date"
              aria-label="Audit history to date"
              title="To date"
              value={endDateFilter}
              onChange={(e) => {
                setEndDateFilter(e.target.value);
                setPage(1);
              }}
              className="h-9 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-700 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            />
          </div>
        }
      >
        <table className="min-w-full divide-y divide-slate-200 text-left text-sm">
          <thead className="bg-slate-50 text-xs font-semibold tracking-wide text-slate-600 uppercase">
            <tr>
              <th className="px-5 py-3">Audit</th>
              <th className="px-4 py-3">Roster</th>
              <th className="px-4 py-3">Action</th>
              <th className="px-4 py-3">Entry</th>
              <th className="px-4 py-3">Changed By</th>
              <th className="px-4 py-3">Changed At</th>
              <th className="px-5 py-3 text-right">Snapshots</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 bg-white">
            {auditQuery.items.map((row) => {
              const actionClass =
                ACTION_BADGE_STYLES[row.change_action] ||
                'border-slate-200 bg-slate-100 text-slate-700';
              return (
                <tr
                  key={row.audit_id}
                  className="transition hover:bg-slate-50/70"
                >
                  <td className="px-5 py-3.5 font-mono text-xs font-semibold text-blue-700">
                    #{row.audit_id}
                  </td>

                  <td className="px-4 py-3.5">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-semibold text-slate-900">
                        #{row.roster_id} ({formatRosterMonthName(row.roster_month)}{' '}
                        {row.roster_year})
                      </span>
                      <MasterStatusBadge status={row.roster_status} />
                    </div>
                  </td>

                  <td className="px-4 py-3.5">
                    <span
                      className={`inline-flex rounded-full border px-2.5 py-0.5 text-xs font-semibold ${actionClass}`}
                    >
                      {row.change_action}
                    </span>
                  </td>

                  <td className="px-4 py-3.5 font-mono text-xs text-indigo-700">
                    {row.entry_id ? `#${row.entry_id}` : 'Deleted'}
                  </td>

                  <td className="px-4 py-3.5 text-sm text-slate-700">
                    {row.changed_by || (
                      <span className="text-xs text-slate-400">Unspecified</span>
                    )}
                  </td>

                  <td className="px-4 py-3.5 font-mono text-xs text-slate-600 tabular-nums">
                    {formatAuditTimestamp(row.changed_at)}
                  </td>

                  <td className="px-5 py-3.5 text-right">
                    <button
                      type="button"
                      onClick={() => setInspectedRow(row)}
                      className="inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 text-xs font-semibold text-slate-700 transition hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700"
                    >
                      <Eye className="h-3.5 w-3.5" />
                      <span>Inspect</span>
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </MasterListSection>

      {inspectedRow ? (
        <AuditSnapshotModal
          auditRow={inspectedRow}
          onClose={() => setInspectedRow(null)}
        />
      ) : null}
    </div>
  );
}

export default AuditHistoryPage;
