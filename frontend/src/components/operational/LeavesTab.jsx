import { useCallback, useState } from 'react';
import { CalendarOff, CheckCircle2, Info, Loader2, Search, XCircle } from 'lucide-react';
import { useDebouncedValue } from '../../hooks/useDebouncedValue';
import { useMasterEntityActions } from '../../hooks/useMasterEntityActions';
import { useMasterListQuery } from '../../hooks/useMasterListQuery';
import { listEmployees } from '../../services/masterDataService';
import {
  buildChangedOperationalPayload,
  createLeave,
  deleteLeave,
  LEAVE_STATUS_OPTIONS,
  LEAVE_TYPE_SUGGESTIONS,
  listLeaves,
  parseOperationalError,
  updateLeave,
} from '../../services/operationalSetupService';
import MasterConfirmDeleteDialog from '../master/MasterConfirmDeleteDialog';
import MasterFeedbackBanner from '../master/MasterFeedbackBanner';
import MasterListSection from '../master/MasterListSection';
import MasterModalShell from '../master/MasterModalShell';
import MasterRowActions from '../master/MasterRowActions';
import MasterStatusBadge from '../master/MasterStatusBadge';

const PAGE_SIZE = 15;

function LeaveFormModal({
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
    start_date: record?.start_date || '',
    end_date: record?.end_date || '',
    leave_type: record?.leave_type || 'Casual',
    reason: record?.reason || '',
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
    const leaveType = formValues.leave_type.trim();

    if (!Number.isInteger(empIdNum) || empIdNum <= 0) {
      setValidationError('Please select an employee.');
      return;
    }
    if (!formValues.start_date || !formValues.end_date) {
      setValidationError('Both start date and end date are required.');
      return;
    }
    if (formValues.end_date < formValues.start_date) {
      setValidationError('End date cannot be earlier than start date.');
      return;
    }
    if (!leaveType) {
      setValidationError('Leave type is required.');
      return;
    }
    if (leaveType.length > 30) {
      setValidationError('Leave type must be at most 30 characters.');
      return;
    }

    if (isEdit) {
      const { changedCount, payload } = buildChangedOperationalPayload(
        'leave',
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
      title={isEdit ? 'Edit Leave Request' : 'Create Leave Request'}
      subtitle={
        isEdit
          ? `Update leave details for ${record.employee_name || 'Employee'}`
          : 'Submit a leave request tracked by roster eligibility rules'
      }
      icon={CalendarOff}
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
            form="leave-form"
            disabled={busy}
            className="inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-xl bg-gradient-to-r from-blue-600 to-indigo-600 px-4 text-sm font-semibold text-white shadow-xs transition hover:from-blue-700 hover:to-indigo-700 disabled:opacity-60"
          >
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
            <span>{isEdit ? 'Save Changes' : 'Create Leave'}</span>
          </button>
        </>
      }
    >
      <form id="leave-form" onSubmit={handleSubmit} className="space-y-4">
        <div>
          <label
            htmlFor="leave-employee"
            className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
          >
            Employee <span className="text-rose-600">*</span>
          </label>
          <select
            id="leave-employee"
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
              htmlFor="leave-start"
              className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
            >
              Start Date <span className="text-rose-600">*</span>
            </label>
            <input
              id="leave-start"
              type="date"
              required
              value={formValues.start_date}
              onChange={(e) => handleFieldChange('start_date', e.target.value)}
              className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="leave-end"
              className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
            >
              End Date <span className="text-rose-600">*</span>
            </label>
            <input
              id="leave-end"
              type="date"
              required
              value={formValues.end_date}
              onChange={(e) => handleFieldChange('end_date', e.target.value)}
              className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            />
          </div>
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div>
            <label
              htmlFor="leave-type"
              className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
            >
              Leave Type <span className="text-rose-600">*</span>
            </label>
            <input
              id="leave-type"
              type="text"
              maxLength={30}
              list="leave-type-options"
              required
              value={formValues.leave_type}
              onChange={(e) => handleFieldChange('leave_type', e.target.value)}
              placeholder="e.g. Casual or Sick"
              className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            />
            <datalist id="leave-type-options">
              {LEAVE_TYPE_SUGGESTIONS.map((opt) => (
                <option key={opt} value={opt} />
              ))}
            </datalist>
          </div>

          <div>
            <label
              htmlFor="leave-status"
              className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
            >
              Status
            </label>
            <select
              id="leave-status"
              value={formValues.status}
              onChange={(e) => handleFieldChange('status', e.target.value)}
              className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            >
              {LEAVE_STATUS_OPTIONS.map((opt) => (
                <option key={opt} value={opt}>
                  {opt}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div>
          <label
            htmlFor="leave-approved-by"
            className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
          >
            Approved / Reviewed By (Optional)
          </label>
          <input
            id="leave-approved-by"
            type="text"
            maxLength={100}
            value={formValues.approved_by}
            onChange={(e) => handleFieldChange('approved_by', e.target.value)}
            placeholder="Optional reviewer name"
            className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
          />
        </div>

        <div>
          <label
            htmlFor="leave-reason"
            className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
          >
            Reason
          </label>
          <textarea
            id="leave-reason"
            rows={3}
            value={formValues.reason}
            onChange={(e) => handleFieldChange('reason', e.target.value)}
            placeholder="Optional notes or reason for leave..."
            className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
          />
        </div>
      </form>
    </MasterModalShell>
  );
}

function LeaveStatusConfirmModal({
  target,
  nextStatus,
  onSuccess,
  onClose,
}) {
  const [approvedBy, setApprovedBy] = useState(target?.approved_by || '');
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState(null);

  const handleConfirm = async (event) => {
    event.preventDefault();
    if (busy || !target) {
      return;
    }
    setBusy(true);
    setErrorMsg(null);
    try {
      const payload = { status: nextStatus };
      if (approvedBy.trim() !== (target.approved_by || '')) {
        payload.approved_by = approvedBy.trim() || null;
      }
      const updated = await updateLeave(target.leave_id, payload);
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
      title={`${nextStatus} Leave Request`}
      subtitle={`${target.employee_name} (${target.start_date} to ${target.end_date})`}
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
            form="leave-status-confirm-form"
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
        id="leave-status-confirm-form"
        onSubmit={handleConfirm}
        className="space-y-4 text-sm text-slate-600"
      >
        <p>
          Confirm changing leave status from{' '}
          <strong>{target.status}</strong> to <strong>{nextStatus}</strong>.
        </p>

        <div>
          <label
            htmlFor="leave-action-actor"
            className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
          >
            Reviewed / Approved By (Optional)
          </label>
          <input
            id="leave-action-actor"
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

function LeavesTab() {
  const [searchInput, setSearchInput] = useState('');
  const [employeeFilter, setEmployeeFilter] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [startDateFilter, setStartDateFilter] = useState('');
  const [endDateFilter, setEndDateFilter] = useState('');
  const [page, setPage] = useState(1);
  const [statusModal, setStatusModal] = useState(null);

  const debouncedSearch = useDebouncedValue(searchInput.trim(), 250);

  const leavesQuery = useMasterListQuery(listLeaves, {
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

  const getLeaveTitle = useCallback((row) => {
    if (!row) {
      return 'Leave Request';
    }
    return `${row.employee_name || row.employee_id} (${row.leave_type}: ${row.start_date} to ${row.end_date})`;
  }, []);

  const actions = useMasterEntityActions({
    entityLabel: 'Leave Request',
    idField: 'leave_id',
    getRecordTitle: getLeaveTitle,
    createFn: createLeave,
    updateFn: updateLeave,
    deleteFn: deleteLeave,
    onSuccessReload: () => {
      leavesQuery.reload();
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
          Only <strong>Approved</strong> leave dates exclude employees from{' '}
          <strong>Working</strong> roster assignments.{' '}
          <strong>Pending</strong>, <strong>Rejected</strong>, and{' '}
          <strong>Cancelled</strong> leaves do not block scheduling.
        </p>
      </div>

      <MasterFeedbackBanner
        feedback={actions.feedback}
        onDismiss={actions.clearFeedback}
      />

      <MasterListSection
        title="Leave Requests"
        subtitle="Track employee leave periods, status transitions, and roster exclusions."
        icon={CalendarOff}
        addLabel="Add Leave"
        onAdd={actions.openCreate}
        onRefresh={() => {
          leavesQuery.reload();
          employeesQuery.reload();
        }}
        loading={leavesQuery.loading}
        error={leavesQuery.error}
        items={leavesQuery.items}
        pagination={leavesQuery.pagination}
        itemLabel="Leaves"
        hasActiveFilters={hasActiveFilters}
        onClearFilters={handleClearFilters}
        onPageChange={setPage}
        emptyTitle="No leave records found"
        emptyDescription="Create a leave request to record planned time off."
        filters={
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
            <div className="relative">
              <Search className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-slate-400" />
              <input
                type="search"
                aria-label="Search leaves"
                value={searchInput}
                onChange={(e) => {
                  setSearchInput(e.target.value);
                  setPage(1);
                }}
                placeholder="Search employee, type, reason..."
                className="h-9 w-full rounded-lg border border-slate-200 bg-white pr-3 pl-9 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
              />
            </div>

            <select
              aria-label="Filter leaves by employee"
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
              aria-label="Filter leaves by status"
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value);
                setPage(1);
              }}
              className="h-9 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-700 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            >
              <option value="">All Statuses</option>
              {LEAVE_STATUS_OPTIONS.map((opt) => (
                <option key={opt} value={opt}>
                  {opt}
                </option>
              ))}
            </select>

            <input
              type="date"
              aria-label="Leave filter from date"
              title="Overlapping from date"
              value={startDateFilter}
              onChange={(e) => {
                setStartDateFilter(e.target.value);
                setPage(1);
              }}
              className="h-9 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-700 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            />

            <input
              type="date"
              aria-label="Leave filter to date"
              title="Overlapping to date"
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
              <th className="px-4 py-3">Type & Reason</th>
              <th className="px-4 py-3">Leave Dates</th>
              <th className="px-4 py-3 text-center">Days</th>
              <th className="px-4 py-3">Status</th>
              <th className="px-5 py-3 text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 bg-white">
            {leavesQuery.items.map((row) => (
              <tr
                key={row.leave_id}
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

                <td className="max-w-xs px-4 py-3.5">
                  <div className="font-medium text-slate-800">
                    {row.leave_type}
                  </div>
                  <div className="mt-0.5 line-clamp-1 text-xs text-slate-500">
                    {row.reason || '—'}
                  </div>
                </td>

                <td className="px-4 py-3.5 font-mono text-xs text-slate-700 tabular-nums">
                  {row.start_date} to {row.end_date}
                </td>

                <td className="px-4 py-3.5 text-center">
                  <span className="inline-flex min-w-7 items-center justify-center rounded-full border border-sky-200 bg-sky-50 px-2 py-0.5 font-mono text-xs font-semibold text-sky-700 tabular-nums">
                    {row.days_count}
                  </span>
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
                          setStatusModal({ target: row, nextStatus: 'Cancelled' })
                        }
                        className="inline-flex h-8 cursor-pointer items-center rounded-lg border border-amber-200 bg-amber-50 px-2.5 text-xs font-medium text-amber-800 transition hover:bg-amber-100"
                      >
                        Cancel Leave
                      </button>
                    ) : null}

                    <MasterRowActions
                      recordTitle={getLeaveTitle(row)}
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
        <LeaveFormModal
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
        <LeaveStatusConfirmModal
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
              message: `${updated.employee_name} leave marked as ${updated.status}.${regenMsg}`,
            });
            leavesQuery.reload();
          }}
        />
      ) : null}

      {actions.deleteTarget ? (
        <MasterConfirmDeleteDialog
          entityLabel="Leave Request"
          recordTitle={getLeaveTitle(actions.deleteTarget)}
          recordMeta={`Status: ${actions.deleteTarget.status} • Days: ${actions.deleteTarget.days_count}`}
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

export default LeavesTab;
