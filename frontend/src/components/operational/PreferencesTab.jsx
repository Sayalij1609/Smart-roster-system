import { useCallback, useState } from 'react';
import { HeartHandshake, Info, Search, Sliders } from 'lucide-react';
import { useDebouncedValue } from '../../hooks/useDebouncedValue';
import { useMasterListQuery } from '../../hooks/useMasterListQuery';
import { listEmployees, listProcesses } from '../../services/masterDataService';
import {
  deleteEmployeePreference,
  listEmployeePreferences,
  parseOperationalError,
  PG_WEEKDAYS,
  upsertEmployeePreference,
} from '../../services/operationalSetupService';
import MasterConfirmDeleteDialog from '../master/MasterConfirmDeleteDialog';
import MasterFeedbackBanner from '../master/MasterFeedbackBanner';
import MasterListSection from '../master/MasterListSection';
import MasterModalShell from '../master/MasterModalShell';
import MasterRowActions from '../master/MasterRowActions';

const PAGE_SIZE = 15;

function PreferenceFormModal({
  record,
  employees,
  processes,
  busy,
  errorMessage,
  onClearError,
  onSubmit,
  onClose,
}) {
  const isEdit = Boolean(record);
  const [employeeId, setEmployeeId] = useState(
    record?.employee_id ? String(record.employee_id) : ''
  );
  const [preferredProcessId, setPreferredProcessId] = useState(
    record?.preferred_process_id ? String(record.preferred_process_id) : ''
  );
  const [shiftStart, setShiftStart] = useState(record?.preferred_shift_start?.slice(0, 5) || '');
  const [shiftEnd, setShiftEnd] = useState(record?.preferred_shift_end?.slice(0, 5) || '');
  const [preferredOffDays, setPreferredOffDays] = useState(
    () => new Set(record?.preferred_off_days || [])
  );
  const [avoidDays, setAvoidDays] = useState(
    () => new Set(record?.avoid_days || [])
  );
  const [maxConsecutive, setMaxConsecutive] = useState(
    record?.max_consecutive_days ? String(record.max_consecutive_days) : '5'
  );
  const [notes, setNotes] = useState(record?.notes || '');
  const [validationError, setValidationError] = useState(null);

  const toggleDay = (setFn, value) => {
    setValidationError(null);
    onClearError?.();
    setFn((prev) => {
      const next = new Set(prev);
      if (next.has(value)) {
        next.delete(value);
      } else {
        next.add(value);
      }
      return next;
    });
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (busy) {
      return;
    }
    const eid = Number(employeeId);
    if (!Number.isInteger(eid) || eid <= 0) {
      setValidationError('Please select an employee.');
      return;
    }
    if (shiftStart && shiftEnd && shiftEnd <= shiftStart) {
      setValidationError('Preferred shift end must be later than shift start.');
      return;
    }
    const maxCons = Number(maxConsecutive);
    if (!Number.isInteger(maxCons) || maxCons < 1 || maxCons > 7) {
      setValidationError('Max consecutive working days must be between 1 and 7.');
      return;
    }

    await onSubmit(eid, {
      preferred_process_id: preferredProcessId ? Number(preferredProcessId) : null,
      preferred_shift_start: shiftStart || null,
      preferred_shift_end: shiftEnd || null,
      preferred_off_days: Array.from(preferredOffDays).sort((a, b) => a - b),
      avoid_days: Array.from(avoidDays).sort((a, b) => a - b),
      max_consecutive_days: maxCons,
      notes: notes.trim() || null,
    });
  };

  return (
    <MasterModalShell
      title={isEdit ? 'Edit Employee Preferences' : 'Configure Employee Preferences'}
      subtitle="Soft preferences guide automated scheduling without overriding mandatory eligibility or staffing rules."
      icon={Sliders}
      busy={busy}
      maxWidthClass="max-w-2xl"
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
            form="preference-form"
            disabled={busy}
            className="inline-flex h-9 cursor-pointer items-center rounded-xl bg-gradient-to-r from-blue-600 to-teal-600 px-4 text-sm font-semibold text-white shadow-xs hover:from-blue-700 hover:to-teal-700 disabled:opacity-60"
          >
            {busy ? 'Saving...' : 'Save Preferences'}
          </button>
        </>
      }
    >
      <form id="preference-form" onSubmit={handleSubmit} className="space-y-4">
        {validationError || errorMessage ? (
          <div
            role="alert"
            className="rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs font-medium text-rose-800"
          >
            {validationError || errorMessage}
          </div>
        ) : null}

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700 uppercase">
              Employee
            </label>
            <select
              value={employeeId}
              onChange={(e) => {
                setValidationError(null);
                setEmployeeId(e.target.value);
              }}
              disabled={isEdit || busy}
              className="h-9 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800 outline-none focus:border-blue-600 disabled:bg-slate-100"
            >
              <option value="">Select employee...</option>
              {employees.map((emp) => (
                <option key={emp.employee_id} value={String(emp.employee_id)}>
                  {emp.full_name} ({emp.employee_code})
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700 uppercase">
              Preferred Queue / Process
            </label>
            <select
              value={preferredProcessId}
              onChange={(e) => setPreferredProcessId(e.target.value)}
              disabled={busy}
              className="h-9 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800 outline-none focus:border-blue-600"
            >
              <option value="">No process preference</option>
              {processes.map((proc) => (
                <option key={proc.process_id} value={String(proc.process_id)}>
                  {proc.process_name} ({proc.process_code})
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700 uppercase">
              Preferred Shift Start
            </label>
            <input
              type="time"
              value={shiftStart}
              onChange={(e) => setShiftStart(e.target.value)}
              className="h-9 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700 uppercase">
              Preferred Shift End
            </label>
            <input
              type="time"
              value={shiftEnd}
              onChange={(e) => setShiftEnd(e.target.value)}
              className="h-9 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-semibold text-slate-700 uppercase">
              Max Consecutive Days (1–7)
            </label>
            <input
              type="number"
              min={1}
              max={7}
              value={maxConsecutive}
              onChange={(e) => setMaxConsecutive(e.target.value)}
              className="h-9 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800"
            />
          </div>
        </div>

        <div>
          <label className="mb-1.5 block text-xs font-semibold text-slate-700 uppercase">
            Preferred Off Weekdays
          </label>
          <div className="flex flex-wrap gap-1.5">
            {PG_WEEKDAYS.map((wd) => {
              const active = preferredOffDays.has(wd.value);
              return (
                <button
                  key={wd.value}
                  type="button"
                  onClick={() => toggleDay(setPreferredOffDays, wd.value)}
                  className={`cursor-pointer rounded-lg border px-2.5 py-1 text-xs font-semibold transition ${
                    active
                      ? 'border-blue-300 bg-blue-50 text-blue-800'
                      : 'border-slate-200 bg-white text-slate-600 hover:bg-slate-50'
                  }`}
                >
                  {wd.short}
                </button>
              );
            })}
          </div>
        </div>

        <div>
          <label className="mb-1.5 block text-xs font-semibold text-slate-700 uppercase">
            Days to Avoid (Soft Penalty)
          </label>
          <div className="flex flex-wrap gap-1.5">
            {PG_WEEKDAYS.map((wd) => {
              const active = avoidDays.has(wd.value);
              return (
                <button
                  key={wd.value}
                  type="button"
                  onClick={() => toggleDay(setAvoidDays, wd.value)}
                  className={`cursor-pointer rounded-lg border px-2.5 py-1 text-xs font-semibold transition ${
                    active
                      ? 'border-amber-300 bg-amber-50 text-amber-800'
                      : 'border-slate-200 bg-white text-slate-600 hover:bg-slate-50'
                  }`}
                >
                  {wd.short}
                </button>
              );
            })}
          </div>
        </div>

        <div>
          <label className="mb-1 block text-xs font-semibold text-slate-700 uppercase">
            Notes
          </label>
          <textarea
            rows={2}
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            placeholder="Optional scheduling preference notes..."
            className="w-full rounded-lg border border-slate-200 bg-white p-2.5 text-sm text-slate-800 outline-none focus:border-blue-600"
          />
        </div>
      </form>
    </MasterModalShell>
  );
}

function PreferencesTab() {
  const [searchInput, setSearchInput] = useState('');
  const [page, setPage] = useState(1);
  const [modalRecord, setModalRecord] = useState(null);
  const [createOpen, setCreateOpen] = useState(false);
  const [formBusy, setFormBusy] = useState(false);
  const [formError, setFormError] = useState(null);
  const [deleteTarget, setDeleteTarget] = useState(null);
  const [deleteBusy, setDeleteBusy] = useState(false);
  const [feedback, setFeedback] = useState(null);

  const debouncedSearch = useDebouncedValue(searchInput.trim(), 250);

  const prefsQuery = useMasterListQuery(listEmployeePreferences, {
    search: debouncedSearch,
    page,
    page_size: PAGE_SIZE,
  });
  const employeesQuery = useMasterListQuery(listEmployees, {
    page: 1,
    page_size: 200,
    status: 'Active',
  });
  const processesQuery = useMasterListQuery(listProcesses, {
    page: 1,
    page_size: 200,
    status: 'Active',
  });

  const handleSave = useCallback(
    async (eid, payload) => {
      setFormError(null);
      setFormBusy(true);
      try {
        const res = await upsertEmployeePreference(eid, payload);
        setCreateOpen(false);
        setModalRecord(null);
        setFeedback({ type: 'success', message: res.message || 'Preferences saved.' });
        prefsQuery.reload();
      } catch (err) {
        const parsed = parseOperationalError(err);
        if (!parsed.isCanceled) {
          setFormError(parsed.message);
        }
      } finally {
        setFormBusy(false);
      }
    },
    [prefsQuery]
  );

  const handleConfirmDelete = async () => {
    if (!deleteTarget || deleteBusy) {
      return;
    }
    setDeleteBusy(true);
    try {
      const res = await deleteEmployeePreference(deleteTarget.employee_id);
      setDeleteTarget(null);
      setFeedback({ type: 'success', message: res.message || 'Preference removed.' });
      prefsQuery.reload();
    } catch (err) {
      const parsed = parseOperationalError(err);
      setFeedback({ type: 'error', message: parsed.message });
    } finally {
      setDeleteBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex items-start gap-2.5 rounded-xl border border-sky-200/80 bg-sky-50/50 px-4 py-3 text-xs text-slate-700">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-blue-600" />
        <p className="leading-relaxed">
          Configure soft scheduling preferences (preferred queue, avoided weekdays, preferred rest days, and max consecutive workdays). During monthly auto-generation, enable <strong>Weight Employee Preferences</strong> to honor these softly after all strict eligibility constraints pass.
        </p>
      </div>

      <MasterFeedbackBanner feedback={feedback} onDismiss={() => setFeedback(null)} />

      <MasterListSection
        title="Employee Scheduling Preferences"
        subtitle="Soft constraints and queue preferences per team member."
        icon={HeartHandshake}
        addLabel="Set Preference"
        onAdd={() => {
          setFormError(null);
          setCreateOpen(true);
        }}
        onRefresh={prefsQuery.reload}
        loading={prefsQuery.loading}
        error={prefsQuery.error}
        items={prefsQuery.items}
        pagination={prefsQuery.pagination}
        itemLabel="Preferences"
        hasActiveFilters={Boolean(debouncedSearch)}
        onClearFilters={() => {
          setSearchInput('');
          setPage(1);
        }}
        onPageChange={setPage}
        emptyTitle="No scheduling preferences saved"
        emptyDescription="Click Set Preference to record preferred processes, off-days, or streak limits."
        filters={
          <div className="relative max-w-sm">
            <Search className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <input
              type="search"
              value={searchInput}
              onChange={(e) => {
                setSearchInput(e.target.value);
                setPage(1);
              }}
              placeholder="Search employee or notes..."
              className="h-9 w-full rounded-lg border border-slate-200 bg-white pr-3 pl-9 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            />
          </div>
        }
      >
        <table className="min-w-full divide-y divide-slate-200 text-left text-sm">
          <thead className="bg-slate-50 text-xs font-semibold tracking-wide text-slate-600 uppercase">
            <tr>
              <th className="px-5 py-3">Employee</th>
              <th className="px-4 py-3">Preferred Process</th>
              <th className="px-4 py-3">Preferred Offs</th>
              <th className="px-4 py-3">Avoid Days</th>
              <th className="px-4 py-3 text-center">Max Streak</th>
              <th className="px-5 py-3 text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 bg-white">
            {prefsQuery.items.map((row) => (
              <tr key={row.preference_id} className="transition hover:bg-slate-50/70">
                <td className="px-5 py-3.5">
                  <div className="font-semibold text-slate-900">{row.employee_name}</div>
                  <div className="mt-0.5 font-mono text-xs text-blue-600">{row.employee_code}</div>
                </td>
                <td className="px-4 py-3.5 text-xs font-medium text-slate-700">
                  {row.preferred_process_name || 'Any Process'}
                </td>
                <td className="px-4 py-3.5 text-xs text-blue-700">
                  {row.preferred_off_day_names?.length > 0
                    ? row.preferred_off_day_names.join(', ')
                    : '—'}
                </td>
                <td className="px-4 py-3.5 text-xs text-amber-800">
                  {row.avoid_day_names?.length > 0 ? row.avoid_day_names.join(', ') : '—'}
                </td>
                <td className="px-4 py-3.5 text-center font-mono text-xs font-semibold text-slate-700">
                  {row.max_consecutive_days}d
                </td>
                <td className="px-5 py-3.5">
                  <div className="flex items-center justify-end">
                    <MasterRowActions
                      recordTitle={`${row.employee_name} preferences`}
                      onEdit={() => {
                        setFormError(null);
                        setModalRecord(row);
                      }}
                      onDelete={() => setDeleteTarget(row)}
                    />
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </MasterListSection>

      {createOpen || modalRecord ? (
        <PreferenceFormModal
          record={modalRecord}
          employees={employeesQuery.items}
          processes={processesQuery.items}
          busy={formBusy}
          errorMessage={formError}
          onClearError={() => setFormError(null)}
          onSubmit={handleSave}
          onClose={() => {
            if (!formBusy) {
              setCreateOpen(false);
              setModalRecord(null);
            }
          }}
        />
      ) : null}

      {deleteTarget ? (
        <MasterConfirmDeleteDialog
          entityLabel="Scheduling Preference"
          recordTitle={deleteTarget.employee_name}
          recordMeta={`Preferred Process: ${deleteTarget.preferred_process_name || 'Any'}`}
          busy={deleteBusy}
          onConfirmDelete={handleConfirmDelete}
          onClose={() => setDeleteTarget(null)}
        />
      ) : null}
    </div>
  );
}

export default PreferencesTab;
