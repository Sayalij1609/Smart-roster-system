import { useCallback, useState } from 'react';
import { Award, CheckCircle2, Info, Loader2, Search, XCircle } from 'lucide-react';
import { useDebouncedValue } from '../../hooks/useDebouncedValue';
import { useMasterEntityActions } from '../../hooks/useMasterEntityActions';
import { useMasterListQuery } from '../../hooks/useMasterListQuery';
import { listEmployees } from '../../services/masterDataService';
import {
  buildChangedOperationalPayload,
  COMPOFF_STATUS_OPTIONS,
  createCompOff,
  deleteCompOff,
  listCompOffs,
  parseOperationalError,
  updateCompOff,
} from '../../services/operationalSetupService';
import MasterConfirmDeleteDialog from '../master/MasterConfirmDeleteDialog';
import MasterFeedbackBanner from '../master/MasterFeedbackBanner';
import MasterListSection from '../master/MasterListSection';
import MasterModalShell from '../master/MasterModalShell';
import MasterRowActions from '../master/MasterRowActions';
import MasterStatusBadge from '../master/MasterStatusBadge';

const PAGE_SIZE = 15;

function CompOffFormModal({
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
    earned_date: record?.earned_date || '',
    off_date: record?.off_date || '',
    status: record?.status || 'Pending',
    approved_by: record?.approved_by || '',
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
    if (!Number.isInteger(empIdNum) || empIdNum <= 0) {
      setValidationError('Please select an employee.');
      return;
    }
    if (!formValues.earned_date) {
      setValidationError('Earned date is required.');
      return;
    }
    if (formValues.off_date && formValues.off_date < formValues.earned_date) {
      setValidationError('Scheduled off date cannot be earlier than earned date.');
      return;
    }

    if (isEdit) {
      const { changedCount, payload } = buildChangedOperationalPayload(
        'compOff',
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
      title={isEdit ? 'Edit Comp-Off Record' : 'Create Comp-Off Record'}
      subtitle={
        isEdit
          ? `Update comp-off details for ${record.employee_name || 'Employee'}`
          : 'Record compensatory off earned date, optional scheduled off date, and status'
      }
      icon={Award}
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
            form="compoff-form"
            disabled={busy}
            className="inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-xl bg-gradient-to-r from-blue-600 to-indigo-600 px-4 text-sm font-semibold text-white shadow-xs transition hover:from-blue-700 hover:to-indigo-700 disabled:opacity-60"
          >
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
            <span>{isEdit ? 'Save Changes' : 'Create Comp-Off'}</span>
          </button>
        </>
      }
    >
      <form id="compoff-form" onSubmit={handleSubmit} className="space-y-4">
        <div>
          <label
            htmlFor="co-employee"
            className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
          >
            Employee <span className="text-rose-600">*</span>
          </label>
          <select
            id="co-employee"
            required
            value={formValues.employee_id}
            onChange={(e) => handleFieldChange('employee_id', e.target.value)}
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

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div>
            <label
              htmlFor="co-earned-date"
              className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
            >
              Earned Date <span className="text-rose-600">*</span>
            </label>
            <input
              id="co-earned-date"
              type="date"
              required
              value={formValues.earned_date}
              onChange={(e) => handleFieldChange('earned_date', e.target.value)}
              className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="co-off-date"
              className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
            >
              Scheduled Off Date
            </label>
            <input
              id="co-off-date"
              type="date"
              value={formValues.off_date}
              onChange={(e) => handleFieldChange('off_date', e.target.value)}
              className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            />
          </div>
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div>
            <label
              htmlFor="co-status"
              className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
            >
              Status
            </label>
            <select
              id="co-status"
              value={formValues.status}
              onChange={(e) => handleFieldChange('status', e.target.value)}
              className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            >
              {COMPOFF_STATUS_OPTIONS.map((opt) => (
                <option key={opt} value={opt}>
                  {opt}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label
              htmlFor="co-approved-by"
              className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
            >
              Approved / Reviewed By (Optional)
            </label>
            <input
              id="co-approved-by"
              type="text"
              maxLength={100}
              value={formValues.approved_by}
              onChange={(e) => handleFieldChange('approved_by', e.target.value)}
              placeholder="Optional reviewer name"
              className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            />
          </div>
        </div>
      </form>
    </MasterModalShell>
  );
}

function CompOffStatusConfirmModal({
  target,
  nextStatus,
  onSuccess,
  onClose,
}) {
  const [offDate, setOffDate] = useState(target?.off_date || '');
  const [approvedBy, setApprovedBy] = useState(target?.approved_by || '');
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState(null);

  const handleConfirm = async (event) => {
    event.preventDefault();
    if (busy || !target) {
      return;
    }
    if (offDate && offDate < target.earned_date) {
      setErrorMsg('Scheduled off date cannot be earlier than earned date.');
      return;
    }

    setBusy(true);
    setErrorMsg(null);
    try {
      const payload = { status: nextStatus };
      if ((offDate || '') !== (target.off_date || '')) {
        payload.off_date = offDate || null;
      }
      if (approvedBy.trim() !== (target.approved_by || '')) {
        payload.approved_by = approvedBy.trim() || null;
      }
      const updated = await updateCompOff(target.comp_off_id, payload);
      onSuccess(updated);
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
      title={`${nextStatus} Comp-Off`}
      subtitle={`${target.employee_name} (Earned: ${target.earned_date})`}
      icon={nextStatus === 'Approved' ? CheckCircle2 : XCircle}
      busy={busy}
      errorMessage={errorMsg}
      maxWidthClass="max-w-md"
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
            form="compoff-status-confirm-form"
            disabled={busy}
            className="inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-xl bg-gradient-to-r from-blue-600 to-indigo-600 px-4 text-sm font-semibold text-white shadow-xs transition hover:from-blue-700 hover:to-indigo-700 disabled:opacity-60"
          >
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
            <span>Mark {nextStatus}</span>
          </button>
        </>
      }
    >
      <form
        id="compoff-status-confirm-form"
        onSubmit={handleConfirm}
        className="space-y-4 text-sm text-slate-600"
      >
        <p>
          Update comp-off status from <strong>{target.status}</strong> to{' '}
          <strong>{nextStatus}</strong>.
        </p>

        <div>
          <label
            htmlFor="co-action-offdate"
            className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
          >
            Scheduled Off Date (Optional)
          </label>
          <input
            id="co-action-offdate"
            type="date"
            value={offDate}
            onChange={(e) => {
              setErrorMsg(null);
              setOffDate(e.target.value);
            }}
            className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
          />
        </div>

        <div>
          <label
            htmlFor="co-action-actor"
            className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
          >
            Approved / Reviewed By (Optional)
          </label>
          <input
            id="co-action-actor"
            type="text"
            maxLength={100}
            value={approvedBy}
            onChange={(e) => setApprovedBy(e.target.value)}
            placeholder="Optional reviewer name"
            className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
          />
        </div>
      </form>
    </MasterModalShell>
  );
}

function CompOffsTab() {
  const [searchInput, setSearchInput] = useState('');
  const [employeeFilter, setEmployeeFilter] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [startDateFilter, setStartDateFilter] = useState('');
  const [endDateFilter, setEndDateFilter] = useState('');
  const [page, setPage] = useState(1);
  const [statusModal, setStatusModal] = useState(null);

  const debouncedSearch = useDebouncedValue(searchInput.trim(), 250);

  const compOffsQuery = useMasterListQuery(listCompOffs, {
    search: debouncedSearch,
    employee_id: employeeFilter ? Number(employeeFilter) : undefined,
    status: statusFilter,
    start_date: startDateFilter,
    end_date: endDateFilter,
    page,
    page_size: PAGE_SIZE,
  });

  const employeesQuery = useMasterListQuery(listEmployees, {
    page: 1,
    page_size: 200,
  });

  const getCompOffTitle = useCallback((row) => {
    if (!row) {
      return 'Comp-Off';
    }
    return `${row.employee_name || row.employee_id} (Earned ${row.earned_date})`;
  }, []);

  const actions = useMasterEntityActions({
    entityLabel: 'Comp-Off',
    idField: 'comp_off_id',
    getRecordTitle: getCompOffTitle,
    createFn: createCompOff,
    updateFn: updateCompOff,
    deleteFn: deleteCompOff,
    onSuccessReload: () => {
      compOffsQuery.reload();
    },
  });

  const hasActiveFilters = Boolean(
    searchInput ||
      employeeFilter ||
      statusFilter ||
      startDateFilter ||
      endDateFilter
  );

  const handleClearFilters = () => {
    setSearchInput('');
    setEmployeeFilter('');
    setStatusFilter('');
    setStartDateFilter('');
    setEndDateFilter('');
    setPage(1);
  };

  return (
    <div className="space-y-4">
      <div className="flex items-start gap-2.5 rounded-xl border border-sky-200/80 bg-sky-50/50 px-4 py-3 text-xs text-slate-700">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-blue-600" />
        <p className="leading-relaxed">
          Only <strong>Approved</strong> comp-offs with a scheduled{' '}
          <strong>Off Date</strong> exclude employees from{' '}
          <strong>Working</strong> assignments on that scheduled off date.{' '}
          <strong>Earned Date</strong> and{' '}
          <strong>Pending / Used / Rejected / Expired</strong> entries never
          block roster assignments.
        </p>
      </div>

      <MasterFeedbackBanner
        feedback={actions.feedback}
        onDismiss={actions.clearFeedback}
      />

      <MasterListSection
        title="Comp-Off Management"
        subtitle="Track compensatory off accruals, scheduled off dates, and approval statuses."
        icon={Award}
        addLabel="Add Comp-Off"
        onAdd={actions.openCreate}
        onRefresh={() => {
          compOffsQuery.reload();
          employeesQuery.reload();
        }}
        loading={compOffsQuery.loading}
        error={compOffsQuery.error}
        items={compOffsQuery.items}
        pagination={compOffsQuery.pagination}
        itemLabel="Comp-Offs"
        hasActiveFilters={hasActiveFilters}
        onClearFilters={handleClearFilters}
        onPageChange={setPage}
        emptyTitle="No comp-off records found"
        emptyDescription="Add a comp-off record with an earned date and optional scheduled off date."
        filters={
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
            <div className="relative">
              <Search className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-slate-400" />
              <input
                type="search"
                aria-label="Search comp-offs"
                value={searchInput}
                onChange={(e) => {
                  setSearchInput(e.target.value);
                  setPage(1);
                }}
                placeholder="Search employee or reviewer..."
                className="h-9 w-full rounded-lg border border-slate-200 bg-white pr-3 pl-9 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
              />
            </div>

            <select
              aria-label="Filter comp-offs by employee"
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
              aria-label="Filter comp-offs by status"
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value);
                setPage(1);
              }}
              className="h-9 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-700 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            >
              <option value="">All Statuses</option>
              {COMPOFF_STATUS_OPTIONS.map((opt) => (
                <option key={opt} value={opt}>
                  {opt}
                </option>
              ))}
            </select>

            <input
              type="date"
              aria-label="Comp-off filter from date"
              title="From date (earned or off date)"
              value={startDateFilter}
              onChange={(e) => {
                setStartDateFilter(e.target.value);
                setPage(1);
              }}
              className="h-9 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-700 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            />

            <input
              type="date"
              aria-label="Comp-off filter to date"
              title="To date (earned or off date)"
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
              <th className="px-5 py-3">Employee</th>
              <th className="px-4 py-3">Earned Date</th>
              <th className="px-4 py-3">Scheduled Off Date</th>
              <th className="px-4 py-3">Status</th>
              <th className="px-5 py-3 text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 bg-white">
            {compOffsQuery.items.map((row) => (
              <tr
                key={row.comp_off_id}
                className="transition hover:bg-slate-50/70"
              >
                <td className="px-5 py-3.5">
                  <div className="font-medium text-slate-900">
                    {row.employee_name}
                  </div>
                  <div className="mt-0.5 font-mono text-xs text-slate-500">
                    {row.employee_code}
                  </div>
                </td>

                <td className="px-4 py-3.5 text-xs text-slate-700 tabular-nums">
                  {row.earned_date}
                </td>

                <td className="px-4 py-3.5 text-xs text-slate-700 tabular-nums">
                  {row.off_date || (
                    <span className="text-slate-400">Unscheduled</span>
                  )}
                </td>

                <td className="px-4 py-3.5">
                  <MasterStatusBadge status={row.status} />
                  {row.approved_by ? (
                    <div className="mt-0.5 text-[11px] text-slate-400">
                      By: {row.approved_by}
                    </div>
                  ) : null}
                </td>

                <td className="px-5 py-3.5">
                  <div className="flex flex-wrap items-center justify-end gap-1.5">
                    {row.status === 'Pending' ? (
                      <>
                        <button
                          type="button"
                          onClick={() =>
                            setStatusModal({ target: row, nextStatus: 'Approved' })
                          }
                          className="inline-flex h-8 cursor-pointer items-center rounded-lg border border-emerald-200 bg-emerald-50 px-2.5 text-xs font-medium text-emerald-700 transition hover:bg-emerald-100"
                        >
                          Approve
                        </button>
                        <button
                          type="button"
                          onClick={() =>
                            setStatusModal({ target: row, nextStatus: 'Rejected' })
                          }
                          className="inline-flex h-8 cursor-pointer items-center rounded-lg border border-rose-200 bg-rose-50 px-2.5 text-xs font-medium text-rose-700 transition hover:bg-rose-100"
                        >
                          Reject
                        </button>
                      </>
                    ) : null}

                    {row.status === 'Approved' ? (
                      <button
                        type="button"
                        onClick={() =>
                          setStatusModal({ target: row, nextStatus: 'Used' })
                        }
                        className="inline-flex h-8 cursor-pointer items-center rounded-lg border border-sky-200 bg-sky-50 px-2.5 text-xs font-semibold text-sky-700 transition hover:bg-sky-100"
                      >
                        Mark Used
                      </button>
                    ) : null}

                    <MasterRowActions
                      recordTitle={getCompOffTitle(row)}
                      status={row.status}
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
        <CompOffFormModal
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

      {statusModal ? (
        <CompOffStatusConfirmModal
          target={statusModal.target}
          nextStatus={statusModal.nextStatus}
          onClose={() => setStatusModal(null)}
          onSuccess={(updated) => {
            setStatusModal(null);
            const regenMsg = updated?.auto_regeneration?.triggered
              ? ` • ${updated.auto_regeneration.message}`
              : '';
            actions.setFeedback({
              type: 'success',
              message: `${updated.employee_name} comp-off marked as ${updated.status}.${regenMsg}`,
            });
            compOffsQuery.reload();
          }}
        />
      ) : null}

      {actions.deleteTarget ? (
        <MasterConfirmDeleteDialog
          entityLabel="Comp-Off"
          recordTitle={getCompOffTitle(actions.deleteTarget)}
          recordMeta={`Off Date: ${actions.deleteTarget.off_date || 'Unscheduled'} • Status: ${actions.deleteTarget.status}`}
          status={actions.deleteTarget.status}
          busy={actions.deleteBusy}
          error={actions.deleteError}
          onConfirmDelete={actions.confirmDelete}
          onClose={actions.closeDelete}
        />
      ) : null}
    </div>
  );
}

export default CompOffsTab;
