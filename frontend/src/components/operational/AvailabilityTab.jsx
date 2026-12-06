import { useCallback, useState } from 'react';
import { CalendarClock, Info, Loader2, Scale, Search, SlidersHorizontal } from 'lucide-react';
import FairWeeklyOffModal from './FairWeeklyOffModal';
import { useDebouncedValue } from '../../hooks/useDebouncedValue';
import { useMasterEntityActions } from '../../hooks/useMasterEntityActions';
import { useMasterListQuery } from '../../hooks/useMasterListQuery';
import { listEmployees } from '../../services/masterDataService';
import {
  AVAILABILITY_TYPE_OPTIONS,
  buildChangedOperationalPayload,
  createAvailability,
  deleteAvailability,
  listAvailability,
  parseOperationalError,
  PG_WEEKDAYS,
  setupWeeklyAvailability,
  updateAvailability,
} from '../../services/operationalSetupService';
import MasterConfirmDeleteDialog from '../master/MasterConfirmDeleteDialog';
import MasterFeedbackBanner from '../master/MasterFeedbackBanner';
import MasterListSection from '../master/MasterListSection';
import MasterModalShell from '../master/MasterModalShell';
import MasterRowActions from '../master/MasterRowActions';
import MasterStatusBadge from '../master/MasterStatusBadge';

const PAGE_SIZE = 15;

function AvailabilityFormModal({
  mode,
  record,
  employees,
  busy,
  errorMessage,
  onClearError,
  onSubmit,
  onClose,
}) {
  const isEdit = mode === 'edit';
  const [formValues, setFormValues] = useState(() => ({
    employee_id: record?.employee_id ? String(record.employee_id) : '',
    day_of_week:
      record?.day_of_week !== undefined && record?.day_of_week !== null
        ? String(record.day_of_week)
        : '1',
    availability_type: record?.availability_type || 'Available',
    effective_from: record?.effective_from || '',
    effective_to: record?.effective_to || '',
  }));
  const [validationError, setValidationError] = useState(null);

  const handleFieldChange = (field, value) => {
    setValidationError(null);
    onClearError?.();
    setFormValues((prev) => ({ ...prev, [field]: value }));
  };

  const handleSubmit = async (event) => {
    event.preventDefault();
    if (busy) {
      return;
    }

    const empIdNum = Number(formValues.employee_id);
    const dowNum = Number(formValues.day_of_week);
    if (!Number.isInteger(empIdNum) || empIdNum <= 0) {
      setValidationError('Please select an employee.');
      return;
    }
    if (!Number.isInteger(dowNum) || dowNum < 0 || dowNum > 6) {
      setValidationError('Please select a valid weekday (Sunday=0 to Saturday=6).');
      return;
    }
    if (!formValues.effective_from) {
      setValidationError('Effective start date is required.');
      return;
    }
    if (formValues.effective_to && formValues.effective_to < formValues.effective_from) {
      setValidationError('Effective end date cannot be earlier than effective start date.');
      return;
    }

    if (isEdit) {
      const { changedCount, payload } = buildChangedOperationalPayload(
        'availability',
        record,
        formValues
      );
      if (changedCount === 0) {
        setValidationError('No changes detected to update.');
        return;
      }
      await onSubmit(payload);
    } else {
      await onSubmit(formValues);
    }
  };

  return (
    <MasterModalShell
      title={isEdit ? 'Edit Availability Rule' : 'Add Availability Rule'}
      subtitle={
        isEdit
          ? `Update weekday schedule rule for ${record.employee_name || 'Employee'}`
          : 'Configure Available or Weekly Off pattern for a specific weekday'
      }
      icon={CalendarClock}
      busy={busy}
      errorMessage={validationError || errorMessage}
      onClose={onClose}
      footer={
        <>
          <button
            type="button"
            onClick={onClose}
            disabled={busy}
            className="inline-flex h-9 cursor-pointer items-center rounded-lg border border-slate-200 bg-white px-4 text-sm font-medium text-slate-700 transition hover:bg-slate-50 disabled:opacity-50"
          >
            Cancel
          </button>
          <button
            type="submit"
            form="availability-form"
            disabled={busy}
            className="inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-xl bg-gradient-to-r from-blue-600 to-indigo-600 px-4 text-sm font-semibold text-white shadow-xs transition hover:from-blue-700 hover:to-indigo-700 disabled:opacity-60"
          >
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
            <span>{isEdit ? 'Save Changes' : 'Create Rule'}</span>
          </button>
        </>
      }
    >
      <form id="availability-form" onSubmit={handleSubmit} className="space-y-4">
        <div>
          <label
            htmlFor="avail-employee"
            className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
          >
            Employee <span className="text-rose-600">*</span>
          </label>
          <select
            id="avail-employee"
            required
            value={formValues.employee_id}
            onChange={(e) => handleFieldChange('employee_id', e.target.value)}
            className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
          >
            <option value="">Select Employee...</option>
            {employees.map((emp) => (
              <option key={emp.employee_id} value={String(emp.employee_id)}>
                {emp.full_name} ({emp.employee_code})
                {String(emp.status).toLowerCase() !== 'active' ? ` [${emp.status}]` : ''}
              </option>
            ))}
          </select>
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div>
            <label
              htmlFor="avail-weekday"
              className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
            >
              Weekday (PG DOW) <span className="text-rose-600">*</span>
            </label>
            <select
              id="avail-weekday"
              required
              value={formValues.day_of_week}
              onChange={(e) => handleFieldChange('day_of_week', e.target.value)}
              className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            >
              {PG_WEEKDAYS.map((wd) => (
                <option key={wd.value} value={String(wd.value)}>
                  {wd.label} ({wd.value})
                </option>
              ))}
            </select>
          </div>

          <div>
            <label
              htmlFor="avail-type"
              className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
            >
              Availability Type <span className="text-rose-600">*</span>
            </label>
            <select
              id="avail-type"
              required
              value={formValues.availability_type}
              onChange={(e) => handleFieldChange('availability_type', e.target.value)}
              className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            >
              {AVAILABILITY_TYPE_OPTIONS.map((opt) => (
                <option key={opt} value={opt}>
                  {opt}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div>
            <label
              htmlFor="avail-from"
              className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
            >
              Effective From <span className="text-rose-600">*</span>
            </label>
            <input
              id="avail-from"
              type="date"
              required
              value={formValues.effective_from}
              onChange={(e) => handleFieldChange('effective_from', e.target.value)}
              className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="avail-to"
              className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
            >
              Effective To
            </label>
            <input
              id="avail-to"
              type="date"
              value={formValues.effective_to}
              onChange={(e) => handleFieldChange('effective_to', e.target.value)}
              className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            />
          </div>
        </div>
      </form>
    </MasterModalShell>
  );
}

function WeeklySetupModal({ employees, onSuccess, onClose }) {
  const [employeeId, setEmployeeId] = useState('');
  const [effectiveFrom, setEffectiveFrom] = useState('');
  const [effectiveTo, setEffectiveTo] = useState('');
  const [days, setDays] = useState(() =>
    PG_WEEKDAYS.map((wd) => ({
      day_of_week: wd.value,
      label: wd.label,
      availability_type: wd.value === 0 ? 'Weekly Off' : 'Available',
    }))
  );
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState(null);

  const handleSubmit = async (event) => {
    event.preventDefault();
    if (busy) {
      return;
    }

    const empIdNum = Number(employeeId);
    if (!Number.isInteger(empIdNum) || empIdNum <= 0) {
      setErrorMsg('Please select an employee.');
      return;
    }
    if (!effectiveFrom) {
      setErrorMsg('Effective start date is required.');
      return;
    }
    if (effectiveTo && effectiveTo < effectiveFrom) {
      setErrorMsg('Effective end date cannot be earlier than effective start date.');
      return;
    }

    setBusy(true);
    setErrorMsg(null);
    try {
      const response = await setupWeeklyAvailability({
        employee_id: empIdNum,
        effective_from: effectiveFrom,
        effective_to: effectiveTo || null,
        days,
      });
      onSuccess(response);
    } catch (err) {
      const parsed = parseOperationalError(err);
      if (!parsed.isCanceled) {
        setErrorMsg(parsed.message);
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <MasterModalShell
      title="Batch Setup 7-Day Availability"
      subtitle="Configure Sunday (0) through Saturday (6) in one atomic transaction"
      icon={SlidersHorizontal}
      busy={busy}
      errorMessage={errorMsg}
      maxWidthClass="max-w-2xl"
      onClose={onClose}
      footer={
        <>
          <button
            type="button"
            onClick={onClose}
            disabled={busy}
            className="inline-flex h-9 cursor-pointer items-center rounded-lg border border-slate-200 bg-white px-4 text-sm font-medium text-slate-700 transition hover:bg-slate-50 disabled:opacity-50"
          >
            Cancel
          </button>
          <button
            type="submit"
            form="weekly-availability-form"
            disabled={busy}
            className="inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-xl bg-gradient-to-r from-blue-600 to-indigo-600 px-4 text-sm font-semibold text-white shadow-xs transition hover:from-blue-700 hover:to-indigo-700 disabled:opacity-60"
          >
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
            <span>Save 7-Day Pattern</span>
          </button>
        </>
      }
    >
      <form
        id="weekly-availability-form"
        onSubmit={handleSubmit}
        className="space-y-4"
      >
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
          <div className="sm:col-span-3">
            <label
              htmlFor="ws-employee"
              className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
            >
              Employee <span className="text-rose-600">*</span>
            </label>
            <select
              id="ws-employee"
              required
              value={employeeId}
              onChange={(e) => {
                setErrorMsg(null);
                setEmployeeId(e.target.value);
              }}
              className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            >
              <option value="">Select Employee...</option>
              {employees.map((emp) => (
                <option key={emp.employee_id} value={String(emp.employee_id)}>
                  {emp.full_name} ({emp.employee_code})
                </option>
              ))}
            </select>
          </div>

          <div>
            <label
              htmlFor="ws-from"
              className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
            >
              Effective From <span className="text-rose-600">*</span>
            </label>
            <input
              id="ws-from"
              type="date"
              required
              value={effectiveFrom}
              onChange={(e) => {
                setErrorMsg(null);
                setEffectiveFrom(e.target.value);
              }}
              className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="ws-to"
              className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
            >
              Effective To
            </label>
            <input
              id="ws-to"
              type="date"
              value={effectiveTo}
              onChange={(e) => {
                setErrorMsg(null);
                setEffectiveTo(e.target.value);
              }}
              className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            />
          </div>
        </div>

        <div className="overflow-hidden rounded-xl border border-slate-200">
          <table className="min-w-full divide-y divide-slate-200 text-left text-sm">
            <thead className="bg-slate-50 text-xs font-semibold text-slate-600 uppercase">
              <tr>
                <th className="px-4 py-2.5">Weekday</th>
                <th className="px-4 py-2.5">PostgreSQL DOW</th>
                <th className="px-4 py-2.5">Setting</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 bg-white">
              {days.map((day, idx) => (
                <tr key={day.day_of_week}>
                  <td className="px-4 py-2.5 font-medium text-slate-900">
                    {day.label}
                  </td>
                  <td className="px-4 py-2.5 font-mono text-xs text-slate-500">
                    {day.day_of_week}
                  </td>
                  <td className="px-4 py-2">
                    <div className="flex gap-2">
                      {AVAILABILITY_TYPE_OPTIONS.map((option) => {
                        const selected = day.availability_type === option;
                        return (
                          <button
                            key={option}
                            type="button"
                            onClick={() =>
                              setDays((prev) =>
                                prev.map((row, rowIdx) =>
                                  rowIdx === idx
                                    ? { ...row, availability_type: option }
                                    : row
                                )
                              )
                            }
                            className={`cursor-pointer rounded-lg border px-3 py-1 text-xs font-medium transition ${
                              selected
                                ? option === 'Available'
                                  ? 'border-emerald-300 bg-emerald-50 text-emerald-800'
                                  : 'border-indigo-300 bg-indigo-50 text-indigo-800'
                                : 'border-slate-200 bg-white text-slate-600 hover:bg-slate-50'
                            }`}
                          >
                            {option}
                          </button>
                        );
                      })}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </form>
    </MasterModalShell>
  );
}

function AvailabilityTab() {
  const [searchInput, setSearchInput] = useState('');
  const [employeeFilter, setEmployeeFilter] = useState('');
  const [weekdayFilter, setWeekdayFilter] = useState('');
  const [typeFilter, setTypeFilter] = useState('');
  const [activeOnFilter, setActiveOnFilter] = useState('');
  const [page, setPage] = useState(1);
  const [weeklyModalOpen, setWeeklyModalOpen] = useState(false);
  const [fairBalanceOpen, setFairBalanceOpen] = useState(false);

  const debouncedSearch = useDebouncedValue(searchInput.trim(), 250);

  const availabilityQuery = useMasterListQuery(listAvailability, {
    search: debouncedSearch,
    employee_id: employeeFilter ? Number(employeeFilter) : undefined,
    day_of_week: weekdayFilter !== '' ? Number(weekdayFilter) : undefined,
    availability_type: typeFilter,
    active_on: activeOnFilter,
    page,
    page_size: PAGE_SIZE,
  });

  const employeesQuery = useMasterListQuery(listEmployees, {
    page: 1,
    page_size: 200,
  });

  const getRuleTitle = useCallback((row) => {
    if (!row) {
      return 'Availability Rule';
    }
    return `${row.employee_name || row.employee_id} - ${row.weekday_name} (${row.availability_type})`;
  }, []);

  const actions = useMasterEntityActions({
    entityLabel: 'Availability Rule',
    idField: 'availability_id',
    getRecordTitle: getRuleTitle,
    createFn: createAvailability,
    updateFn: updateAvailability,
    deleteFn: deleteAvailability,
    onSuccessReload: () => {
      availabilityQuery.reload();
    },
  });

  const handleToggleType = async (record) => {
    const nextType =
      record.availability_type === 'Available' ? 'Weekly Off' : 'Available';
    try {
      const updated = await updateAvailability(record.availability_id, {
        availability_type: nextType,
      });
      const regenMsg = updated?.auto_regeneration?.triggered
        ? ` • ${updated.auto_regeneration.message}`
        : '';
      actions.setFeedback({
        type: 'success',
        message: `${record.employee_name} on ${record.weekday_name} set to ${updated.availability_type}.${regenMsg}`,
      });
      availabilityQuery.reload();
    } catch (err) {
      const parsed = parseOperationalError(err);
      if (!parsed.isCanceled) {
        actions.setFeedback({ type: 'error', message: parsed.message });
      }
    }
  };

  const hasActiveFilters = Boolean(
    searchInput ||
      employeeFilter ||
      weekdayFilter !== '' ||
      typeFilter ||
      activeOnFilter
  );

  const handleClearFilters = () => {
    setSearchInput('');
    setEmployeeFilter('');
    setWeekdayFilter('');
    setTypeFilter('');
    setActiveOnFilter('');
    setPage(1);
  };

  return (
    <div className="space-y-4">
      <div className="flex items-start gap-2.5 rounded-xl border border-sky-200/80 bg-sky-50/50 px-4 py-3 text-xs text-slate-700">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-blue-600" />
        <p className="leading-relaxed">
          Weekday availability rules (PostgreSQL convention{' '}
          <strong>0 = Sunday</strong> through <strong>6 = Saturday</strong>)
          govern recurring <strong>Available</strong> vs{' '}
          <strong>Weekly Off</strong> eligibility across effective date ranges. To
          retire a rule without deleting history, edit its{' '}
          <strong>Effective To</strong> date; specific absent dates are recorded
          under <strong>Leaves</strong> or <strong>Comp-Offs</strong>.
        </p>
      </div>

      <MasterFeedbackBanner
        feedback={actions.feedback}
        onDismiss={actions.clearFeedback}
      />

      <MasterListSection
        title="Employee Availability & Weekly Offs"
        subtitle="Configure recurring weekly availability windows and weekly off days per employee."
        icon={CalendarClock}
        addLabel="Add Rule"
        onAdd={actions.openCreate}
        onRefresh={() => {
          availabilityQuery.reload();
          employeesQuery.reload();
        }}
        loading={availabilityQuery.loading}
        error={availabilityQuery.error}
        items={availabilityQuery.items}
        pagination={availabilityQuery.pagination}
        itemLabel="Availability Rules"
        hasActiveFilters={hasActiveFilters}
        onClearFilters={handleClearFilters}
        onPageChange={setPage}
        emptyTitle="No availability rules found"
        emptyDescription="Add single weekday rules or batch-configure a 7-day weekly pattern."
        filters={
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="grid flex-1 grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
                <div className="relative">
                  <Search className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-slate-400" />
                  <input
                    type="search"
                    aria-label="Search availability by employee"
                    value={searchInput}
                    onChange={(e) => {
                      setSearchInput(e.target.value);
                      setPage(1);
                    }}
                    placeholder="Search employee..."
                    className="h-9 w-full rounded-lg border border-slate-200 bg-white pr-3 pl-9 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
                  />
                </div>

                <select
                  aria-label="Filter availability by employee"
                  value={employeeFilter}
                  onChange={(e) => {
                    setEmployeeFilter(e.target.value);
                    setPage(1);
                  }}
                  className="h-9 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-700 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
                >
                  <option value="">All Employees</option>
                  {employeesQuery.items.map((emp) => (
                    <option key={emp.employee_id} value={String(emp.employee_id)}>
                      {emp.full_name}
                    </option>
                  ))}
                </select>

                <select
                  aria-label="Filter availability by weekday"
                  value={weekdayFilter}
                  onChange={(e) => {
                    setWeekdayFilter(e.target.value);
                    setPage(1);
                  }}
                  className="h-9 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-700 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
                >
                  <option value="">All Weekdays</option>
                  {PG_WEEKDAYS.map((wd) => (
                    <option key={wd.value} value={String(wd.value)}>
                      {wd.label} ({wd.value})
                    </option>
                  ))}
                </select>

                <select
                  aria-label="Filter availability by type"
                  value={typeFilter}
                  onChange={(e) => {
                    setTypeFilter(e.target.value);
                    setPage(1);
                  }}
                  className="h-9 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-700 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
                >
                  <option value="">All Types</option>
                  {AVAILABILITY_TYPE_OPTIONS.map((opt) => (
                    <option key={opt} value={opt}>
                      {opt}
                    </option>
                  ))}
                </select>

                <input
                  type="date"
                  aria-label="Filter rules effective on date"
                  title="Effective on date"
                  value={activeOnFilter}
                  onChange={(e) => {
                    setActiveOnFilter(e.target.value);
                    setPage(1);
                  }}
                  className="h-9 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-700 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
                />
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={() => setWeeklyModalOpen(true)}
                  className="inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-lg border border-sky-200 bg-sky-50 px-3 text-xs font-semibold text-sky-800 transition hover:bg-sky-100"
                >
                  <SlidersHorizontal className="h-3.5 w-3.5" />
                  <span>7-Day Weekly Setup</span>
                </button>
                <button
                  type="button"
                  onClick={() => setFairBalanceOpen(true)}
                  className="inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-lg border border-teal-200 bg-teal-50 px-3 text-xs font-semibold text-teal-800 transition hover:bg-teal-100"
                >
                  <Scale className="h-3.5 w-3.5" />
                  <span>Balance Weekly Offs</span>
                </button>
              </div>
            </div>
          </div>
        }
      >
        <table className="min-w-full divide-y divide-slate-200 text-left text-sm">
          <thead className="bg-slate-50 text-xs font-semibold tracking-wide text-slate-600 uppercase">
            <tr>
              <th className="px-5 py-3">Employee</th>
              <th className="px-4 py-3">Weekday</th>
              <th className="px-4 py-3">Availability</th>
              <th className="px-4 py-3">Effective From</th>
              <th className="px-4 py-3">Effective To</th>
              <th className="px-5 py-3 text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 bg-white">
            {availabilityQuery.items.map((row) => (
              <tr
                key={row.availability_id}
                className="transition hover:bg-slate-50/70"
              >
                <td className="px-5 py-3.5">
                  <div className="font-semibold text-slate-900">
                    {row.employee_name}
                  </div>
                  <div className="mt-0.5 font-mono text-xs text-blue-600">
                    {row.employee_code}
                  </div>
                </td>

                <td className="px-4 py-3.5 text-slate-700">
                  <span className="font-medium">{row.weekday_name}</span>
                  <span className="ml-1.5 font-mono text-xs text-slate-400">
                    ({row.day_of_week})
                  </span>
                </td>

                <td className="px-4 py-3.5">
                  <MasterStatusBadge status={row.availability_type} />
                </td>

                <td className="px-4 py-3.5 font-mono text-xs text-slate-600 tabular-nums">
                  {row.effective_from}
                </td>

                <td className="px-4 py-3.5 font-mono text-xs text-slate-600 tabular-nums">
                  {row.effective_to || (
                    <span className="font-sans text-slate-400">Ongoing</span>
                  )}
                </td>

                <td className="px-5 py-3.5">
                  <div className="flex items-center justify-end gap-2">
                    <button
                      type="button"
                      onClick={() => handleToggleType(row)}
                      className="inline-flex h-8 cursor-pointer items-center rounded-lg border border-slate-200 bg-white px-2.5 text-xs font-semibold text-slate-700 transition hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700"
                    >
                      Switch Type
                    </button>
                    <MasterRowActions
                      recordTitle={getRuleTitle(row)}
                      status={row.availability_type}
                      onEdit={() => actions.openEdit(row)}
                      onDelete={() => actions.openDelete(row)}
                    />
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </MasterListSection>

      {actions.formModal ? (
        <AvailabilityFormModal
          mode={actions.formModal.mode}
          record={actions.formModal.record}
          employees={employeesQuery.items}
          busy={actions.formBusy}
          errorMessage={actions.formError}
          onClearError={() => actions.setFormError(null)}
          onSubmit={actions.submitForm}
          onClose={actions.closeFormModal}
        />
      ) : null}

      {weeklyModalOpen ? (
        <WeeklySetupModal
          employees={employeesQuery.items}
          onClose={() => setWeeklyModalOpen(false)}
          onSuccess={(response) => {
            setWeeklyModalOpen(false);
            const regenMsg = response?.auto_regeneration?.triggered
              ? ` • ${response.auto_regeneration.message}`
              : '';
            actions.setFeedback({
              type: 'success',
              message: `${response?.message || 'Weekly availability configured.'}${regenMsg}`,
            });
            availabilityQuery.reload();
          }}
        />
      ) : null}

      {fairBalanceOpen ? (
        <FairWeeklyOffModal
          onClose={() => setFairBalanceOpen(false)}
          onApplied={(response) => {
            setFairBalanceOpen(false);
            actions.setFeedback({
              type: 'success',
              message: response?.message || 'Balanced weekly offs applied successfully.',
            });
            availabilityQuery.reload();
          }}
        />
      ) : null}

      {actions.deleteTarget ? (
        <MasterConfirmDeleteDialog
          entityLabel="Availability Rule"
          recordTitle={getRuleTitle(actions.deleteTarget)}
          recordMeta={`Effective: ${actions.deleteTarget.effective_from} to ${actions.deleteTarget.effective_to || 'Ongoing'}`}
          status={actions.deleteTarget.availability_type}
          busy={actions.deleteBusy}
          error={actions.deleteError}
          onConfirmDelete={actions.confirmDelete}
          onClose={actions.closeDelete}
        />
      ) : null}
    </div>
  );
}

export default AvailabilityTab;
